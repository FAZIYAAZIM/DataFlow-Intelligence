
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.user import User
from app.models.workflow import Workflow


# ============================================================
# Test Helpers
# ============================================================


def create_user(db_session):
    user = User(
        full_name="Workflow Test User",
        email=f"workflow-{uuid.uuid4()}@example.com",
        hashed_password="test_hashed_password",
    )

    db_session.add(user)
    db_session.flush()

    return user


def create_workflow(db_session, user_id, **kwargs):
    values = {
        "user_id": user_id,
        "name": f"Test Workflow {uuid.uuid4()}",
    }

    values.update(kwargs)

    workflow = Workflow(**values)

    db_session.add(workflow)
    db_session.flush()

    return workflow


def assert_constraint_violation(
    db_session,
    user_id,
    constraint_name,
    **kwargs,
):
    with pytest.raises(IntegrityError) as exc:
        create_workflow(
            db_session,
            user_id,
            **kwargs,
        )

    assert (
        exc.value.orig.diag.constraint_name
        == constraint_name
    )

    assert exc.value.orig.sqlstate == "23514"

    db_session.rollback()


# ============================================================
# 1. Workflow Creation and Defaults
# ============================================================


def test_create_workflow(db_session):
    user = create_user(db_session)

    workflow = create_workflow(
        db_session,
        user.id,
        name="Revenue Monitoring",
        description="Monitor unusual revenue changes",
        trigger_type="anomaly_detected",
        status="active",
    )

    assert workflow.id is not None
    assert workflow.user_id == user.id
    assert workflow.name == "Revenue Monitoring"
    assert workflow.trigger_type == "anomaly_detected"
    assert workflow.status == "active"


def test_workflow_default_values(db_session):
    user = create_user(db_session)

    workflow = create_workflow(
        db_session,
        user.id,
    )

    db_session.refresh(workflow)

    assert workflow.trigger_type == "manual"
    assert workflow.status == "draft"
    assert workflow.version == 1
    assert workflow.max_retries == 3
    assert workflow.timeout_seconds == 300
    assert workflow.trigger_config == {}
    assert workflow.settings == {}

    assert workflow.definition == {
        "nodes": [],
        "edges": [],
    }

    assert workflow.description is None
    assert workflow.last_executed_at is None
    assert workflow.created_at is not None
    assert workflow.updated_at is not None


# ============================================================
# 2. JSONB Configuration Storage
# ============================================================


def test_workflow_trigger_config(db_session):
    user = create_user(db_session)

    config = {
        "event": "anomaly_detected",
        "minimum_score": 0.75,
        "severity": ["high", "critical"],
    }

    workflow = create_workflow(
        db_session,
        user.id,
        trigger_type="anomaly_detected",
        trigger_config=config,
    )

    db_session.refresh(workflow)

    assert workflow.trigger_config == config


def test_workflow_definition_storage(db_session):
    user = create_user(db_session)

    definition = {
        "nodes": [
            {
                "id": "trigger_1",
                "type": "trigger",
            },
            {
                "id": "action_1",
                "type": "generate_report",
            },
        ],
        "edges": [
            {
                "source": "trigger_1",
                "target": "action_1",
            },
        ],
    }

    workflow = create_workflow(
        db_session,
        user.id,
        definition=definition,
    )

    db_session.refresh(workflow)

    assert workflow.definition == definition


def test_workflow_settings_storage(db_session):
    user = create_user(db_session)

    settings = {
        "execution_mode": "sequential",
        "logging": {
            "enabled": True,
            "level": "info",
        },
    }

    workflow = create_workflow(
        db_session,
        user.id,
        settings=settings,
    )

    db_session.refresh(workflow)

    assert workflow.settings == settings


# ============================================================
# 3. Unique Names and Ownership
# ============================================================


def test_duplicate_workflow_name_rejected(db_session):
    user = create_user(db_session)

    create_workflow(
        db_session,
        user.id,
        name="Revenue Monitor",
    )

    with pytest.raises(IntegrityError) as exc:
        create_workflow(
            db_session,
            user.id,
            name="Revenue Monitor",
        )

    assert (
        exc.value.orig.diag.constraint_name
        == "uq_workflows_user_name"
    )

    assert exc.value.orig.sqlstate == "23505"

    db_session.rollback()


def test_same_name_different_users(db_session):
    user_a = create_user(db_session)
    user_b = create_user(db_session)

    workflow_a = create_workflow(
        db_session,
        user_a.id,
        name="Revenue Monitor",
    )

    workflow_b = create_workflow(
        db_session,
        user_b.id,
        name="Revenue Monitor",
    )

    assert workflow_a.id != workflow_b.id
    assert workflow_a.name == workflow_b.name
    assert workflow_a.user_id != workflow_b.user_id


def test_multiple_workflows_same_user(db_session):
    user = create_user(db_session)

    create_workflow(
        db_session,
        user.id,
        name="Revenue Monitor",
    )

    create_workflow(
        db_session,
        user.id,
        name="Inventory Monitor",
    )

    workflows = db_session.scalars(
        select(Workflow).where(
            Workflow.user_id == user.id
        )
    ).all()

    assert len(workflows) == 2


# ============================================================
# 4. Empty Name Validation
# ============================================================


@pytest.mark.parametrize("name", ["", "   "])
def test_empty_workflow_name_rejected(
    db_session,
    name,
):
    user = create_user(db_session)

    assert_constraint_violation(
        db_session,
        user.id,
        "ck_workflows_name_not_empty",
        name=name,
    )


# ============================================================
# 5. Trigger Type Validation
# ============================================================


def test_supported_trigger_types(db_session):
    user = create_user(db_session)

    trigger_types = [
        "manual",
        "schedule",
        "data_ingested",
        "anomaly_detected",
        "webhook",
    ]

    for trigger_type in trigger_types:
        workflow = create_workflow(
            db_session,
            user.id,
            trigger_type=trigger_type,
        )

        assert workflow.trigger_type == trigger_type


def test_invalid_trigger_type(db_session):
    user = create_user(db_session)

    assert_constraint_violation(
        db_session,
        user.id,
        "ck_workflows_trigger_type",
        trigger_type="unknown_trigger",
    )


# ============================================================
# 6. Workflow Status Validation
# ============================================================


def test_supported_workflow_statuses(db_session):
    user = create_user(db_session)

    statuses = [
        "draft",
        "active",
        "paused",
        "archived",
    ]

    for status in statuses:
        workflow = create_workflow(
            db_session,
            user.id,
            status=status,
        )

        assert workflow.status == status


def test_invalid_workflow_status(db_session):
    user = create_user(db_session)

    assert_constraint_violation(
        db_session,
        user.id,
        "ck_workflows_status",
        status="unknown_status",
    )


# ============================================================
# 7. Version Validation
# ============================================================


def test_valid_workflow_version(db_session):
    user = create_user(db_session)

    workflow = create_workflow(
        db_session,
        user.id,
        version=5,
    )

    assert workflow.version == 5


def test_invalid_workflow_version(db_session):
    user = create_user(db_session)

    assert_constraint_violation(
        db_session,
        user.id,
        "ck_workflows_version",
        version=0,
    )


# ============================================================
# 8. Retry Boundary Validation
# ============================================================


@pytest.mark.parametrize("max_retries", [0, 10])
def test_valid_retry_boundaries(
    db_session,
    max_retries,
):
    user = create_user(db_session)

    workflow = create_workflow(
        db_session,
        user.id,
        max_retries=max_retries,
    )

    assert workflow.max_retries == max_retries


@pytest.mark.parametrize("max_retries", [-1, 11])
def test_invalid_retry_boundaries(
    db_session,
    max_retries,
):
    user = create_user(db_session)

    assert_constraint_violation(
        db_session,
        user.id,
        "ck_workflows_max_retries",
        max_retries=max_retries,
    )


# ============================================================
# 9. Timeout Boundary Validation
# ============================================================


@pytest.mark.parametrize("timeout_seconds", [1, 86400])
def test_valid_timeout_boundaries(
    db_session,
    timeout_seconds,
):
    user = create_user(db_session)

    workflow = create_workflow(
        db_session,
        user.id,
        timeout_seconds=timeout_seconds,
    )

    assert workflow.timeout_seconds == timeout_seconds


@pytest.mark.parametrize("timeout_seconds", [0, 86401])
def test_invalid_timeout_boundaries(
    db_session,
    timeout_seconds,
):
    user = create_user(db_session)

    assert_constraint_violation(
        db_session,
        user.id,
        "ck_workflows_timeout_seconds",
        timeout_seconds=timeout_seconds,
    )


# ============================================================
# 10. JSON Object Validation
# ============================================================


def test_invalid_trigger_config_object(db_session):
    user = create_user(db_session)

    assert_constraint_violation(
        db_session,
        user.id,
        "ck_workflows_trigger_config_object",
        trigger_config=["invalid"],
    )


def test_invalid_settings_object(db_session):
    user = create_user(db_session)

    assert_constraint_violation(
        db_session,
        user.id,
        "ck_workflows_settings_object",
        settings=["invalid"],
    )


def test_invalid_definition_object(db_session):
    user = create_user(db_session)

    with pytest.raises(IntegrityError) as exc:
        create_workflow(
            db_session,
            user.id,
            definition=["invalid"],
        )

    assert exc.value.orig.sqlstate == "23514"

    assert exc.value.orig.diag.constraint_name in {
        "ck_workflows_definition_object",
        "ck_workflows_definition_structure",
    }

    db_session.rollback()


# ============================================================
# 11. Workflow Graph Structure Validation
# ============================================================


@pytest.mark.parametrize(
    "definition",
    [
        {"edges": []},
        {"nodes": []},
        {"nodes": {}, "edges": []},
        {"nodes": [], "edges": {}},
    ],
    ids=[
        "missing_nodes",
        "missing_edges",
        "invalid_nodes_type",
        "invalid_edges_type",
    ],
)
def test_invalid_workflow_definition_structure(
    db_session,
    definition,
):
    user = create_user(db_session)

    assert_constraint_violation(
        db_session,
        user.id,
        "ck_workflows_definition_structure",
        definition=definition,
    )


# ============================================================
# 12. Foreign Key and Cascade Deletion
# ============================================================


def test_invalid_user_foreign_key(db_session):
    with pytest.raises(IntegrityError) as exc:
        create_workflow(
            db_session,
            uuid.uuid4(),
        )

    assert exc.value.orig.sqlstate == "23503"

    db_session.rollback()


def test_user_cascade_deletes_workflows(db_session):
    user = create_user(db_session)

    workflow_a = create_workflow(
        db_session,
        user.id,
    )

    workflow_b = create_workflow(
        db_session,
        user.id,
    )

    workflow_ids = [
        workflow_a.id,
        workflow_b.id,
    ]

    db_session.delete(user)
    db_session.flush()
    db_session.expire_all()

    workflows = db_session.scalars(
        select(Workflow).where(
            Workflow.id.in_(workflow_ids)
        )
    ).all()

    assert len(workflows) == 0


# ============================================================
# 13. Filtering and Timestamp Persistence
# ============================================================


def test_filter_workflows_by_status(db_session):
    user = create_user(db_session)

    active = create_workflow(
        db_session,
        user.id,
        status="active",
    )

    create_workflow(
        db_session,
        user.id,
        status="paused",
    )

    create_workflow(
        db_session,
        user.id,
        status="draft",
    )

    workflows = db_session.scalars(
        select(Workflow).where(
            Workflow.user_id == user.id,
            Workflow.status == "active",
        )
    ).all()

    assert len(workflows) == 1
    assert workflows[0].id == active.id


def test_filter_workflows_by_trigger(db_session):
    user = create_user(db_session)

    scheduled = create_workflow(
        db_session,
        user.id,
        trigger_type="schedule",
        status="active",
    )

    create_workflow(
        db_session,
        user.id,
        trigger_type="manual",
        status="active",
    )

    workflows = db_session.scalars(
        select(Workflow).where(
            Workflow.user_id == user.id,
            Workflow.trigger_type == "schedule",
            Workflow.status == "active",
        )
    ).all()

    assert len(workflows) == 1
    assert workflows[0].id == scheduled.id


def test_workflow_execution_timestamp(db_session):
    user = create_user(db_session)

    workflow = create_workflow(
        db_session,
        user.id,
    )

    assert workflow.last_executed_at is None

    executed_at = datetime.now(timezone.utc)

    workflow.last_executed_at = executed_at

    db_session.flush()
    db_session.refresh(workflow)

    assert workflow.last_executed_at == executed_at
    assert workflow.last_executed_at.tzinfo is not None
