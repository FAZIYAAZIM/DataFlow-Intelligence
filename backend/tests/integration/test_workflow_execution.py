
import uuid
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.user import User
from app.models.workflow import Workflow
from app.models.workflow_execution import WorkflowExecution


# ============================================================
# Test Helpers
# ============================================================


def create_user(db_session):
    user = User(
        full_name="Workflow Execution Test User",
        email=f"execution-{uuid.uuid4()}@example.com",
        hashed_password="test_hashed_password",
    )

    db_session.add(user)
    db_session.flush()

    return user


def create_workflow(db_session, user_id, **kwargs):
    values = {
        "user_id": user_id,
        "name": f"Execution Workflow {uuid.uuid4()}",
    }

    values.update(kwargs)

    workflow = Workflow(**values)

    db_session.add(workflow)
    db_session.flush()

    return workflow


def create_snapshot(workflow):
    return {
        "definition": deepcopy(workflow.definition),
        "trigger_config": deepcopy(workflow.trigger_config),
        "settings": deepcopy(workflow.settings),
    }


def create_execution(db_session, workflow, **kwargs):
    values = {
        "workflow_id": workflow.id,
        "workflow_version": workflow.version,
        "workflow_snapshot": create_snapshot(workflow),
        "trigger_type": workflow.trigger_type,
        "max_retries": workflow.max_retries,
        "timeout_seconds": workflow.timeout_seconds,
    }

    values.update(kwargs)

    execution = WorkflowExecution(**values)

    db_session.add(execution)
    db_session.flush()

    return execution


@pytest.fixture
def workflow(db_session):
    user = create_user(db_session)

    return create_workflow(
        db_session,
        user.id,
    )


def assert_constraint_violation(
    db_session,
    workflow,
    constraint_name,
    **kwargs,
):
    with pytest.raises(IntegrityError) as exc:
        create_execution(
            db_session,
            workflow,
            **kwargs,
        )

    actual_sqlstate = exc.value.orig.sqlstate
    actual_constraint = exc.value.orig.diag.constraint_name

    db_session.rollback()

    assert actual_sqlstate == "23514"

    if isinstance(constraint_name, str):
        expected_constraints = (constraint_name,)
    else:
        expected_constraints = tuple(constraint_name)

    assert actual_constraint in expected_constraints, (
        f"Expected one of {expected_constraints}, "
        f"but PostgreSQL reported {actual_constraint}"
    )


# ============================================================
# 1. Creation and Default Values
# ============================================================


def test_create_execution(db_session, workflow):
    execution = create_execution(
        db_session,
        workflow,
    )

    db_session.refresh(execution)

    assert isinstance(execution.id, uuid.UUID)
    assert execution.workflow_id == workflow.id
    assert execution.workflow_version == workflow.version
    assert execution.trigger_type == workflow.trigger_type
    assert execution.max_retries == workflow.max_retries
    assert execution.timeout_seconds == workflow.timeout_seconds
    assert execution.workflow_snapshot == create_snapshot(workflow)


def test_execution_default_values(db_session, workflow):
    execution = create_execution(
        db_session,
        workflow,
    )

    db_session.refresh(execution)

    assert execution.status == "pending"
    assert execution.attempt == 1
    assert execution.trigger_payload == {}
    assert execution.input_data == {}
    assert execution.output_data == {}
    assert execution.step_results == []
    assert execution.error_details == {}

    assert execution.idempotency_key is None
    assert execution.error_message is None
    assert execution.duration_ms is None
    assert execution.next_retry_at is None
    assert execution.started_at is None
    assert execution.finished_at is None
    assert execution.cancelled_at is None

    assert execution.created_at is not None
    assert execution.updated_at is not None
    assert execution.created_at.tzinfo is not None
    assert execution.updated_at.tzinfo is not None


# ============================================================
# 2. JSONB Persistence
# ============================================================


@pytest.mark.parametrize(
    "field,value",
    [
        (
            "trigger_payload",
            {"event": "anomaly_detected", "score": 0.92},
        ),
        (
            "input_data",
            {"dataset": "revenue", "records": [10, 20, 30]},
        ),
        (
            "output_data",
            {"report": "Revenue analysis completed"},
        ),
        (
            "step_results",
            [
                {
                    "node_id": "analysis_1",
                    "status": "completed",
                    "duration_ms": 120,
                }
            ],
        ),
        (
            "error_details",
            {"code": "TIMEOUT", "retryable": True},
        ),
    ],
)
def test_jsonb_persistence(
    db_session,
    workflow,
    field,
    value,
):
    execution = create_execution(
        db_session,
        workflow,
        **{field: value},
    )

    db_session.refresh(execution)

    assert getattr(execution, field) == value


def test_historical_snapshot_persistence(
    db_session,
    workflow,
):
    execution = create_execution(
        db_session,
        workflow,
    )

    original_snapshot = deepcopy(
        execution.workflow_snapshot
    )

    workflow.definition = {
        "nodes": [
            {"id": "new_node", "type": "action"}
        ],
        "edges": [],
    }

    workflow.version = 2

    db_session.flush()
    db_session.refresh(execution)

    assert execution.workflow_version == 1
    assert execution.workflow_snapshot == original_snapshot

    assert (
        execution.workflow_snapshot["definition"]
        != workflow.definition
    )


# ============================================================
# 3. Idempotency and Uniqueness
# ============================================================


def test_duplicate_idempotency_key(
    db_session,
    workflow,
):
    create_execution(
        db_session,
        workflow,
        idempotency_key="event-1001",
    )

    with pytest.raises(IntegrityError) as exc:
        create_execution(
            db_session,
            workflow,
            idempotency_key="event-1001",
        )

    assert exc.value.orig.sqlstate == "23505"

    assert (
        exc.value.orig.diag.constraint_name
        == "uq_workflow_executions_idempotency"
    )

    db_session.rollback()


def test_same_key_different_workflows(
    db_session,
    workflow,
):
    second_workflow = create_workflow(
        db_session,
        workflow.user_id,
    )

    first = create_execution(
        db_session,
        workflow,
        idempotency_key="shared-key",
    )

    second = create_execution(
        db_session,
        second_workflow,
        idempotency_key="shared-key",
    )

    assert first.id != second.id


def test_multiple_null_idempotency_keys(
    db_session,
    workflow,
):
    first = create_execution(
        db_session,
        workflow,
    )

    second = create_execution(
        db_session,
        workflow,
    )

    assert first.id != second.id
    assert first.idempotency_key is None
    assert second.idempotency_key is None


@pytest.mark.parametrize("key", ["", "   "])
def test_empty_idempotency_key(
    db_session,
    workflow,
    key,
):
    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_idempotency_not_empty",
        idempotency_key=key,
    )


# ============================================================
# 4. Status and Trigger Validation
# ============================================================


def test_supported_statuses(db_session, workflow):
    now = datetime.now(timezone.utc)

    statuses = {
        "pending": {},
        "running": {
            "started_at": now,
        },
        "completed": {
            "started_at": now,
            "finished_at": now,
        },
        "retrying": {
            "started_at": now,
            "next_retry_at": now + timedelta(minutes=5),
        },
        "failed": {
            "started_at": now,
            "finished_at": now,
        },
        "cancelled": {
            "finished_at": now,
            "cancelled_at": now,
        },
        "timed_out": {
            "started_at": now,
            "finished_at": now,
        },
    }

    for status, fields in statuses.items():
        execution = create_execution(
            db_session,
            workflow,
            status=status,
            **fields,
        )

        assert execution.status == status


def test_invalid_status(db_session, workflow):
    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_status",
        status="unknown",
    )


def test_supported_trigger_types(
    db_session,
    workflow,
):
    trigger_types = [
        "manual",
        "schedule",
        "data_ingested",
        "anomaly_detected",
        "webhook",
    ]

    for trigger_type in trigger_types:
        execution = create_execution(
            db_session,
            workflow,
            trigger_type=trigger_type,
        )

        assert execution.trigger_type == trigger_type


def test_invalid_trigger_type(db_session, workflow):
    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_trigger_type",
        trigger_type="invalid_trigger",
    )


# ============================================================
# 5. Version and Attempt Validation
# ============================================================


def test_valid_workflow_version(
    db_session,
    workflow,
):
    execution = create_execution(
        db_session,
        workflow,
        workflow_version=5,
    )

    assert execution.workflow_version == 5


def test_invalid_workflow_version(
    db_session,
    workflow,
):
    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_version",
        workflow_version=0,
    )


def test_invalid_attempt(db_session, workflow):
    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_attempt",
        attempt=0,
    )


def test_attempt_limit_exceeded(
    db_session,
    workflow,
):
    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_attempt_limit",
        attempt=5,
        max_retries=3,
    )


# ============================================================
# 6. Retry Boundaries and Exhaustion
# ============================================================


@pytest.mark.parametrize("max_retries", [0, 10])
def test_valid_retry_boundaries(
    db_session,
    workflow,
    max_retries,
):
    execution = create_execution(
        db_session,
        workflow,
        max_retries=max_retries,
    )

    assert execution.max_retries == max_retries



@pytest.mark.parametrize(
    "max_retries,expected_constraints",
    [
        (
            -1,
            (
                "ck_workflow_executions_max_retries",
                "ck_workflow_executions_attempt_limit",
            ),
        ),
        (
            11,
            (
                "ck_workflow_executions_max_retries",
            ),
        ),
    ],
    ids=["below_minimum", "above_maximum"],
)
def test_invalid_retry_boundaries(
    db_session,
    workflow,
    max_retries,
    expected_constraints,
):
    assert_constraint_violation(
        db_session,
        workflow,
        expected_constraints,
        max_retries=max_retries,
    )
  

def test_retry_available(db_session, workflow):
    now = datetime.now(timezone.utc)

    execution = create_execution(
        db_session,
        workflow,
        status="retrying",
        attempt=3,
        max_retries=3,
        started_at=now,
        next_retry_at=now + timedelta(minutes=5),
    )

    assert execution.status == "retrying"
    assert execution.attempt == 3


def test_retry_exhausted(db_session, workflow):
    now = datetime.now(timezone.utc)

    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_retry_available",
        status="retrying",
        attempt=4,
        max_retries=3,
        started_at=now,
        next_retry_at=now + timedelta(minutes=5),
    )


# ============================================================
# 7. Timeout and Duration Validation
# ============================================================


@pytest.mark.parametrize("timeout_seconds", [1, 86400])
def test_valid_timeout_boundaries(
    db_session,
    workflow,
    timeout_seconds,
):
    execution = create_execution(
        db_session,
        workflow,
        timeout_seconds=timeout_seconds,
    )

    assert execution.timeout_seconds == timeout_seconds


@pytest.mark.parametrize("timeout_seconds", [0, 86401])
def test_invalid_timeout_boundaries(
    db_session,
    workflow,
    timeout_seconds,
):
    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_timeout",
        timeout_seconds=timeout_seconds,
    )


def test_valid_duration(db_session, workflow):
    now = datetime.now(timezone.utc)

    execution = create_execution(
        db_session,
        workflow,
        status="completed",
        started_at=now,
        finished_at=now + timedelta(milliseconds=1500),
        duration_ms=1500,
    )

    assert execution.duration_ms == 1500


def test_negative_duration(db_session, workflow):
    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_duration",
        duration_ms=-1,
    )


# ============================================================
# 8. JSONB Type Validation
# ============================================================


@pytest.mark.parametrize(
    "field,value,constraint",
    [
        (
            "workflow_snapshot",
            [],
            "ck_workflow_executions_snapshot_object",
        ),
        (
            "trigger_payload",
            [],
            "ck_workflow_executions_trigger_payload_object",
        ),
        (
            "input_data",
            [],
            "ck_workflow_executions_input_object",
        ),
        (
            "output_data",
            [],
            "ck_workflow_executions_output_object",
        ),
        (
            "step_results",
            {},
            "ck_workflow_executions_step_results_array",
        ),
        (
            "error_details",
            [],
            "ck_workflow_executions_error_details_object",
        ),
    ],
)
def test_invalid_jsonb_type(
    db_session,
    workflow,
    field,
    value,
    constraint,
):
    assert_constraint_violation(
        db_session,
        workflow,
        constraint,
        **{field: value},
    )


# ============================================================
# 9. Snapshot Structure Validation
# ============================================================


@pytest.mark.parametrize(
    "snapshot",
    [
        {},
        {
            "trigger_config": {},
            "settings": {},
        },
        {
            "definition": {},
            "settings": {},
        },
        {
            "definition": {},
            "trigger_config": {},
        },
        {
            "definition": [],
            "trigger_config": {},
            "settings": {},
        },
    ],
    ids=[
        "empty_snapshot",
        "missing_definition",
        "missing_trigger_config",
        "missing_settings",
        "invalid_definition_type",
    ],
)
def test_invalid_snapshot_structure(
    db_session,
    workflow,
    snapshot,
):
    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_snapshot_structure",
        workflow_snapshot=snapshot,
    )


# ============================================================
# 10. Lifecycle and Timestamp Consistency
# ============================================================


def test_running_without_start_time(
    db_session,
    workflow,
):
    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_running_started",
        status="running",
    )


@pytest.mark.parametrize(
    "status",
    ["completed", "failed", "cancelled", "timed_out"],
)
def test_terminal_without_finish_time(
    db_session,
    workflow,
    status,
):
    fields = {"status": status}

    if status == "cancelled":
        fields["cancelled_at"] = datetime.now(
            timezone.utc
        )

    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_terminal_finished",
        **fields,
    )


def test_retrying_without_schedule(
    db_session,
    workflow,
):
    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_retry_schedule",
        status="retrying",
    )


def test_non_retrying_with_schedule(
    db_session,
    workflow,
):
    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_retry_schedule",
        status="pending",
        next_retry_at=datetime.now(timezone.utc),
    )


def test_cancelled_without_timestamp(
    db_session,
    workflow,
):
    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_cancelled_timestamp",
        status="cancelled",
        finished_at=datetime.now(timezone.utc),
    )


def test_finish_before_start(db_session, workflow):
    now = datetime.now(timezone.utc)

    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_finish_time",
        status="completed",
        started_at=now,
        finished_at=now - timedelta(seconds=10),
    )


def test_cancellation_before_start(
    db_session,
    workflow,
):
    now = datetime.now(timezone.utc)

    assert_constraint_violation(
        db_session,
        workflow,
        "ck_workflow_executions_cancel_time",
        status="cancelled",
        started_at=now,
        finished_at=now,
        cancelled_at=now - timedelta(seconds=10),
    )


# ============================================================
# 11. Foreign Key and Cascade Deletion
# ============================================================


def test_invalid_workflow_foreign_key(
    db_session,
    workflow,
):
    with pytest.raises(IntegrityError) as exc:
        create_execution(
            db_session,
            workflow,
            workflow_id=uuid.uuid4(),
        )

    assert exc.value.orig.sqlstate == "23503"

    assert (
        exc.value.orig.diag.constraint_name
        == "workflow_executions_workflow_id_fkey"
    )

    db_session.rollback()


def test_workflow_cascade_deletion(
    db_session,
    workflow,
):
    first = create_execution(db_session, workflow)
    second = create_execution(db_session, workflow)

    execution_ids = [first.id, second.id]

    db_session.delete(workflow)
    db_session.flush()
    db_session.expire_all()

    results = db_session.scalars(
        select(WorkflowExecution).where(
            WorkflowExecution.id.in_(execution_ids)
        )
    ).all()

    assert results == []


def test_user_multilevel_cascade(
    db_session,
    workflow,
):
    execution = create_execution(
        db_session,
        workflow,
    )

    execution_id = execution.id
    workflow_id = workflow.id

    user = db_session.get(User, workflow.user_id)

    db_session.delete(user)
    db_session.flush()
    db_session.expire_all()

    executions = db_session.scalars(
        select(WorkflowExecution).where(
            WorkflowExecution.id == execution_id
        )
    ).all()

    workflows = db_session.scalars(
        select(Workflow).where(
            Workflow.id == workflow_id
        )
    ).all()

    assert executions == []
    assert workflows == []


# ============================================================
# 12. Query Filtering and Retry Discovery
# ============================================================


def test_filter_executions_by_status(
    db_session,
    workflow,
):
    now = datetime.now(timezone.utc)

    pending = create_execution(
        db_session,
        workflow,
    )

    create_execution(
        db_session,
        workflow,
        status="running",
        started_at=now,
    )

    results = db_session.scalars(
        select(WorkflowExecution).where(
            WorkflowExecution.workflow_id == workflow.id,
            WorkflowExecution.status == "pending",
        )
    ).all()

    assert len(results) == 1
    assert results[0].id == pending.id


def test_filter_executions_by_workflow(
    db_session,
    workflow,
):
    second_workflow = create_workflow(
        db_session,
        workflow.user_id,
    )

    first = create_execution(db_session, workflow)

    create_execution(
        db_session,
        second_workflow,
    )

    results = db_session.scalars(
        select(WorkflowExecution).where(
            WorkflowExecution.workflow_id == workflow.id
        )
    ).all()

    assert len(results) == 1
    assert results[0].id == first.id


def test_discover_due_retries(db_session, workflow):
    now = datetime.now(timezone.utc)

    due = create_execution(
        db_session,
        workflow,
        status="retrying",
        next_retry_at=now - timedelta(minutes=1),
    )

    create_execution(
        db_session,
        workflow,
        status="retrying",
        next_retry_at=now + timedelta(minutes=10),
    )

    create_execution(
        db_session,
        workflow,
        status="pending",
    )

    results = db_session.scalars(
        select(WorkflowExecution).where(
            WorkflowExecution.workflow_id == workflow.id,
            WorkflowExecution.status == "retrying",
            WorkflowExecution.next_retry_at <= now,
        )
    ).all()

    assert len(results) == 1
    assert results[0].id == due.id
