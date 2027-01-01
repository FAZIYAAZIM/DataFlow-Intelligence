
import uuid
from datetime import datetime, timezone, timedelta

import pytest
from pydantic import ValidationError

from app.models import WorkflowExecution

from app.schemas import (
    WorkflowSnapshot,
    WorkflowExecutionRequest,
    WorkflowExecutionCreate,
    WorkflowExecutionResponse,
    WorkflowExecutionStatus,
    WorkflowExecutionFilter,
    WorkflowExecutionListResponse,
    WorkflowTriggerType,
    PaginationMeta,
)


# ============================================================
# Shared fixtures
# ============================================================


@pytest.fixture
def snapshot_data():
    return {
        "definition": {
            "nodes": [
                {"id": "trigger_1", "type": "trigger"},
                {"id": "action_1", "type": "generate_report"},
            ],
            "edges": [
                {
                    "source": "trigger_1",
                    "target": "action_1",
                },
            ],
        },
        "trigger_config": {
            "secret": "example-trigger-secret",
        },
        "settings": {
            "token": "example-settings-token",
        },
    }


@pytest.fixture
def execution_data(snapshot_data):
    return {
        "workflow_id": uuid.uuid4(),
        "workflow_version": 1,
        "workflow_snapshot": snapshot_data,
        "trigger_type": "manual",
        "trigger_payload": {"event": "manual_execution"},
        "idempotency_key": "execution-001",
        "max_retries": 3,
        "timeout_seconds": 300,
        "input_data": {"sales": 15000},
    }


# ============================================================
# Workflow snapshot tests
# ============================================================


class TestWorkflowSnapshot:

    def test_valid_snapshot(self, snapshot_data):
        snapshot = WorkflowSnapshot(**snapshot_data)

        assert len(snapshot.definition.nodes) == 2
        assert len(snapshot.definition.edges) == 1

    def test_configuration_preserved(self, snapshot_data):
        snapshot = WorkflowSnapshot(**snapshot_data)

        assert snapshot.trigger_config == (
            snapshot_data["trigger_config"]
        )

        assert snapshot.settings == snapshot_data["settings"]

    def test_empty_definition_allowed(self):
        snapshot = WorkflowSnapshot(
            definition={"nodes": [], "edges": []},
            trigger_config={},
            settings={},
        )

        assert snapshot.definition.nodes == []
        assert snapshot.definition.edges == []

    @pytest.mark.parametrize(
        "field",
        ["definition", "trigger_config", "settings"],
    )
    def test_missing_required_fields(self, snapshot_data, field):
        snapshot_data.pop(field)

        with pytest.raises(ValidationError):
            WorkflowSnapshot(**snapshot_data)

    @pytest.mark.parametrize(
        "field",
        ["trigger_config", "settings"],
    )
    @pytest.mark.parametrize(
        "value",
        [None, [], "invalid", 123, {"value": object()}],
    )
    def test_invalid_configuration(
        self, snapshot_data, field, value
    ):
        snapshot_data[field] = value

        with pytest.raises(ValidationError):
            WorkflowSnapshot(**snapshot_data)

    def test_invalid_graph_rejected(self, snapshot_data):
        snapshot_data["definition"]["edges"].append(
            {
                "source": "action_1",
                "target": "trigger_1",
            }
        )

        with pytest.raises(ValidationError):
            WorkflowSnapshot(**snapshot_data)

    def test_unknown_node_rejected(self, snapshot_data):
        snapshot_data["definition"]["edges"].append(
            {
                "source": "trigger_1",
                "target": "unknown",
            }
        )

        with pytest.raises(ValidationError):
            WorkflowSnapshot(**snapshot_data)

    def test_sensitive_configuration_hidden_from_repr(
        self, snapshot_data
    ):
        snapshot = WorkflowSnapshot(**snapshot_data)

        assert "example-trigger-secret" not in repr(snapshot)
        assert "example-settings-token" not in repr(snapshot)

    def test_snapshot_serialization(self, snapshot_data):
        snapshot = WorkflowSnapshot(**snapshot_data)

        data = snapshot.model_dump(mode="json")

        assert set(data) == {
            "definition",
            "trigger_config",
            "settings",
        }

        assert len(data["definition"]["nodes"]) == 2

    def test_extra_fields_rejected(self, snapshot_data):
        snapshot_data["version"] = 2

        with pytest.raises(ValidationError):
            WorkflowSnapshot(**snapshot_data)


# ============================================================
# Public execution request tests
# ============================================================


class TestWorkflowExecutionRequest:

    def test_default_request(self):
        request = WorkflowExecutionRequest()

        assert request.input_data == {}
        assert request.idempotency_key is None

    def test_valid_request(self):
        request = WorkflowExecutionRequest(
            input_data={"sales": 15000},
            idempotency_key="execution-001",
        )

        assert request.input_data["sales"] == 15000
        assert request.idempotency_key == "execution-001"

    @pytest.mark.parametrize(
        "value",
        [
            {},
            {"value": None},
            {"enabled": True},
            {"items": [1, 2, 3]},
            {"nested": {"value": 100}},
        ],
    )
    def test_valid_input_data(self, value):
        request = WorkflowExecutionRequest(
            input_data=value
        )

        assert request.input_data == value

    @pytest.mark.parametrize(
        "value",
        [None, [], "invalid", 100, {"value": object()}],
    )
    def test_invalid_input_data(self, value):
        with pytest.raises(ValidationError):
            WorkflowExecutionRequest(input_data=value)

    @pytest.mark.parametrize(
        "key",
        [None, "A", "A" * 255],
    )
    def test_valid_idempotency_keys(self, key):
        request = WorkflowExecutionRequest(
            idempotency_key=key
        )

        assert request.idempotency_key == key

    @pytest.mark.parametrize(
        "key",
        ["", " ", "   ", "A" * 256],
    )
    def test_invalid_idempotency_keys(self, key):
        with pytest.raises(ValidationError):
            WorkflowExecutionRequest(
                idempotency_key=key
            )

    def test_key_whitespace_removed(self):
        request = WorkflowExecutionRequest(
            idempotency_key="  execution-001  "
        )

        assert request.idempotency_key == "execution-001"

    @pytest.mark.parametrize(
        "field, value",
        [
            ("id", uuid.uuid4()),
            ("workflow_id", uuid.uuid4()),
            ("workflow_version", 2),
            ("workflow_snapshot", {}),
            ("trigger_type", "manual"),
            ("trigger_payload", {}),
            ("status", "running"),
            ("attempt", 2),
            ("max_retries", 10),
            ("timeout_seconds", 86400),
            ("output_data", {}),
            ("step_results", []),
            ("error_message", "Example error"),
            ("started_at", None),
            ("finished_at", None),
        ],
    )
    def test_server_controlled_fields(self, field, value):
        with pytest.raises(ValidationError):
            WorkflowExecutionRequest(
                **{field: value}
            )

    def test_sensitive_input_hidden_from_repr(self):
        request = WorkflowExecutionRequest(
            input_data={
                "token": "example-sensitive-input"
            }
        )

        assert "example-sensitive-input" not in repr(request)

    def test_default_input_isolation(self):
        first = WorkflowExecutionRequest()
        second = WorkflowExecutionRequest()

        first.input_data["value"] = 100

        assert second.input_data == {}


# ============================================================
# Internal execution creation tests
# ============================================================


class TestWorkflowExecutionCreate:

    def test_valid_creation(self, execution_data):
        execution = WorkflowExecutionCreate(
            **execution_data
        )

        assert execution.workflow_version == 1
        assert execution.max_retries == 3
        assert execution.timeout_seconds == 300

        assert execution.trigger_type == (
            WorkflowTriggerType.MANUAL
        )

    def test_snapshot_conversion(self, execution_data):
        execution = WorkflowExecutionCreate(
            **execution_data
        )

        assert isinstance(
            execution.workflow_snapshot,
            WorkflowSnapshot,
        )

    def test_default_optional_fields(self, execution_data):
        execution_data.pop("trigger_payload")
        execution_data.pop("input_data")
        execution_data.pop("idempotency_key")

        execution = WorkflowExecutionCreate(
            **execution_data
        )

        assert execution.trigger_payload == {}
        assert execution.input_data == {}
        assert execution.idempotency_key is None

    def test_uuid_string_conversion(self, execution_data):
        workflow_id = execution_data["workflow_id"]

        execution_data["workflow_id"] = str(workflow_id)

        execution = WorkflowExecutionCreate(
            **execution_data
        )

        assert execution.workflow_id == workflow_id

    @pytest.mark.parametrize(
        "trigger_type",
        [
            "manual",
            "schedule",
            "data_ingested",
            "anomaly_detected",
            "webhook",
        ],
    )
    def test_valid_trigger_types(
        self, execution_data, trigger_type
    ):
        execution_data["trigger_type"] = trigger_type

        execution = WorkflowExecutionCreate(
            **execution_data
        )

        assert execution.trigger_type == (
            WorkflowTriggerType(trigger_type)
        )

    @pytest.mark.parametrize("version", [1, 2, 100])
    def test_valid_versions(self, execution_data, version):
        execution_data["workflow_version"] = version

        execution = WorkflowExecutionCreate(
            **execution_data
        )

        assert execution.workflow_version == version

    @pytest.mark.parametrize("retries", [0, 1, 3, 10])
    def test_valid_retry_limits(
        self, execution_data, retries
    ):
        execution_data["max_retries"] = retries

        execution = WorkflowExecutionCreate(
            **execution_data
        )

        assert execution.max_retries == retries

    @pytest.mark.parametrize(
        "timeout",
        [1, 300, 3600, 86400],
    )
    def test_valid_timeouts(self, execution_data, timeout):
        execution_data["timeout_seconds"] = timeout

        execution = WorkflowExecutionCreate(
            **execution_data
        )

        assert execution.timeout_seconds == timeout

    @pytest.mark.parametrize(
        "field, value",
        [
            ("workflow_id", "invalid"),
            ("workflow_id", None),
            ("workflow_version", 0),
            ("workflow_version", -1),
            ("workflow_version", True),
            ("workflow_version", "1"),
            ("workflow_snapshot", None),
            ("workflow_snapshot", {}),
            ("workflow_snapshot", []),
            ("trigger_type", "unknown"),
            ("trigger_type", None),
            ("trigger_payload", None),
            ("trigger_payload", []),
            ("trigger_payload", {"value": object()}),
            ("input_data", None),
            ("input_data", []),
            ("input_data", {"value": object()}),
            ("idempotency_key", ""),
            ("idempotency_key", "   "),
            ("idempotency_key", "A" * 256),
            ("max_retries", -1),
            ("max_retries", 11),
            ("max_retries", True),
            ("max_retries", "3"),
            ("timeout_seconds", 0),
            ("timeout_seconds", 86401),
            ("timeout_seconds", True),
            ("timeout_seconds", "300"),
        ],
    )
    def test_invalid_creation(
        self, execution_data, field, value
    ):
        execution_data[field] = value

        with pytest.raises(ValidationError):
            WorkflowExecutionCreate(**execution_data)

    @pytest.mark.parametrize(
        "field",
        [
            "workflow_id",
            "workflow_version",
            "workflow_snapshot",
            "trigger_type",
            "max_retries",
            "timeout_seconds",
        ],
    )
    def test_missing_required_fields(
        self, execution_data, field
    ):
        execution_data.pop(field)

        with pytest.raises(ValidationError):
            WorkflowExecutionCreate(**execution_data)

    @pytest.mark.parametrize(
        "field, value",
        [
            ("id", uuid.uuid4()),
            ("status", "completed"),
            ("attempt", 2),
            ("duration_ms", 1000),
            ("output_data", {}),
            ("step_results", []),
            ("error_details", {}),
            ("started_at", None),
            ("finished_at", None),
            ("cancelled_at", None),
            ("next_retry_at", None),
            ("created_at", None),
            ("updated_at", None),
        ],
    )
    def test_protected_fields(
        self, execution_data, field, value
    ):
        execution_data[field] = value

        with pytest.raises(ValidationError):
            WorkflowExecutionCreate(**execution_data)

    def test_sensitive_fields_hidden_from_repr(
        self, execution_data
    ):
        execution_data["input_data"] = {
            "token": "example-input-secret"
        }

        execution_data["trigger_payload"] = {
            "token": "example-payload-secret"
        }

        execution = WorkflowExecutionCreate(
            **execution_data
        )

        serialized = repr(execution)

        assert "example-input-secret" not in serialized
        assert "example-payload-secret" not in serialized
        assert "example-trigger-secret" not in serialized
        assert "example-settings-token" not in serialized


# ============================================================
# ORM execution fixture
# ============================================================


@pytest.fixture
def orm_execution(snapshot_data):
    now = datetime.now(timezone.utc)

    return WorkflowExecution(
        id=uuid.uuid4(),
        workflow_id=uuid.uuid4(),
        workflow_version=1,
        workflow_snapshot=snapshot_data,
        trigger_type="manual",
        trigger_payload={
            "token": "example-payload-secret"
        },
        idempotency_key="execution-001",
        status="pending",
        attempt=1,
        max_retries=3,
        timeout_seconds=300,
        input_data={
            "token": "example-input-secret"
        },
        output_data={
            "token": "example-output-secret"
        },
        step_results=[
            {"result": "example-step-secret"}
        ],
        error_message="example-error-message",
        error_details={
            "details": "example-error-secret"
        },
        duration_ms=None,
        next_retry_at=None,
        started_at=None,
        finished_at=None,
        cancelled_at=None,
        created_at=now,
        updated_at=now,
    )


# ============================================================
# Execution response tests
# ============================================================


class TestWorkflowExecutionResponse:

    def test_orm_serialization(self, orm_execution):
        response = WorkflowExecutionResponse.model_validate(
            orm_execution
        )

        assert response.id == orm_execution.id
        assert response.workflow_id == orm_execution.workflow_id

        assert response.status == (
            WorkflowExecutionStatus.PENDING
        )

    def test_response_fields(self, orm_execution):
        response = WorkflowExecutionResponse.model_validate(
            orm_execution
        )

        assert set(response.model_dump()) == {
            "id",
            "workflow_id",
            "workflow_version",
            "trigger_type",
            "status",
            "attempt",
            "max_retries",
            "timeout_seconds",
            "duration_ms",
            "next_retry_at",
            "started_at",
            "finished_at",
            "cancelled_at",
            "created_at",
            "updated_at",
        }

    def test_sensitive_fields_excluded(self, orm_execution):
        response = WorkflowExecutionResponse.model_validate(
            orm_execution
        )

        protected_fields = {
            "workflow_snapshot",
            "trigger_payload",
            "input_data",
            "output_data",
            "step_results",
            "error_message",
            "error_details",
            "idempotency_key",
        }

        assert protected_fields.isdisjoint(
            response.model_dump()
        )

    def test_sensitive_values_excluded(self, orm_execution):
        response = WorkflowExecutionResponse.model_validate(
            orm_execution
        )

        serialized = response.model_dump_json()

        for secret in [
            "example-trigger-secret",
            "example-settings-token",
            "example-payload-secret",
            "example-input-secret",
            "example-output-secret",
            "example-step-secret",
            "example-error-message",
            "example-error-secret",
        ]:
            assert secret not in serialized

    @pytest.mark.parametrize(
        "status",
        [
            "pending",
            "running",
            "completed",
            "retrying",
            "failed",
            "cancelled",
            "timed_out",
        ],
    )
    def test_valid_lifecycle_states(
        self, orm_execution, status
    ):
        now = orm_execution.created_at

        orm_execution.status = status

        if status != "pending":
            orm_execution.started_at = now

        if status in {
            "completed",
            "failed",
            "cancelled",
            "timed_out",
        }:
            orm_execution.finished_at = (
                now + timedelta(seconds=10)
            )

            orm_execution.duration_ms = 10000

        if status == "retrying":
            orm_execution.next_retry_at = (
                now + timedelta(seconds=60)
            )

        if status == "cancelled":
            orm_execution.cancelled_at = (
                orm_execution.finished_at
            )

        response = WorkflowExecutionResponse.model_validate(
            orm_execution
        )

        assert response.status == (
            WorkflowExecutionStatus(status)
        )

    @pytest.mark.parametrize(
        "field, value",
        [
            ("workflow_version", 0),
            ("workflow_version", -1),
            ("attempt", 0),
            ("attempt", -1),
            ("max_retries", -1),
            ("max_retries", 11),
            ("timeout_seconds", 0),
            ("timeout_seconds", 86401),
            ("duration_ms", -1),
            ("status", "unknown"),
            ("trigger_type", "unknown"),
        ],
    )
    def test_invalid_response_fields(
        self, orm_execution, field, value
    ):
        setattr(orm_execution, field, value)

        with pytest.raises(ValidationError):
            WorkflowExecutionResponse.model_validate(
                orm_execution
            )

    @pytest.mark.parametrize(
        "duration",
        [None, 0, 1000, 1000000],
    )
    def test_valid_duration(self, orm_execution, duration):
        orm_execution.duration_ms = duration

        response = WorkflowExecutionResponse.model_validate(
            orm_execution
        )

        assert response.duration_ms == duration

    @pytest.mark.parametrize(
        "field",
        [
            "next_retry_at",
            "started_at",
            "finished_at",
            "cancelled_at",
            "created_at",
            "updated_at",
        ],
    )
    def test_naive_timestamps(self, orm_execution, field):
        setattr(
            orm_execution,
            field,
            datetime(2027, 1, 1),
        )

        with pytest.raises(ValidationError) as exc:
            WorkflowExecutionResponse.model_validate(
                orm_execution
            )

        assert any(
            error["loc"] == (field,)
            and error["type"] == "timezone_aware"
            for error in exc.value.errors()
        )


# ============================================================
# Retry lifecycle tests
# ============================================================


class TestExecutionRetryLifecycle:

    @pytest.mark.parametrize(
        "attempt, max_retries",
        [
            (1, 0),
            (1, 3),
            (3, 3),
            (4, 3),
            (11, 10),
        ],
    )
    def test_valid_attempt_limits(
        self, orm_execution, attempt, max_retries
    ):
        orm_execution.attempt = attempt
        orm_execution.max_retries = max_retries

        response = WorkflowExecutionResponse.model_validate(
            orm_execution
        )

        assert response.attempt == attempt

    @pytest.mark.parametrize(
        "attempt, max_retries",
        [
            (2, 0),
            (5, 3),
            (12, 10),
        ],
    )
    def test_attempt_limit_exceeded(
        self, orm_execution, attempt, max_retries
    ):
        orm_execution.attempt = attempt
        orm_execution.max_retries = max_retries

        with pytest.raises(
            ValidationError,
            match="Attempt exceeds the allowed retry limit",
        ):
            WorkflowExecutionResponse.model_validate(
                orm_execution
            )

    def test_retrying_requires_timestamp(self, orm_execution):
        orm_execution.status = "retrying"

        with pytest.raises(
            ValidationError,
            match="Retrying execution requires next_retry_at",
        ):
            WorkflowExecutionResponse.model_validate(
                orm_execution
            )

    @pytest.mark.parametrize(
        "attempt, max_retries",
        [
            (1, 0),
            (4, 3),
            (11, 10),
        ],
    )
    def test_no_remaining_retries(
        self, orm_execution, attempt, max_retries
    ):
        orm_execution.status = "retrying"
        orm_execution.attempt = attempt
        orm_execution.max_retries = max_retries

        orm_execution.next_retry_at = (
            orm_execution.created_at
            + timedelta(seconds=60)
        )

        with pytest.raises(
            ValidationError,
            match="No remaining retries are available",
        ):
            WorkflowExecutionResponse.model_validate(
                orm_execution
            )

    @pytest.mark.parametrize(
        "attempt, max_retries",
        [(1, 1), (2, 3), (3, 3), (10, 10)],
    )
    def test_remaining_retries(
        self, orm_execution, attempt, max_retries
    ):
        orm_execution.status = "retrying"
        orm_execution.attempt = attempt
        orm_execution.max_retries = max_retries

        orm_execution.next_retry_at = (
            orm_execution.created_at
            + timedelta(seconds=60)
        )

        response = WorkflowExecutionResponse.model_validate(
            orm_execution
        )

        assert response.status == (
            WorkflowExecutionStatus.RETRYING
        )

    @pytest.mark.parametrize(
        "status",
        [
            "pending",
            "running",
            "completed",
            "failed",
            "cancelled",
            "timed_out",
        ],
    )
    def test_retry_timestamp_forbidden(
        self, orm_execution, status
    ):
        now = orm_execution.created_at

        orm_execution.status = status
        orm_execution.started_at = now

        if status in {
            "completed",
            "failed",
            "cancelled",
            "timed_out",
        }:
            orm_execution.finished_at = now

        if status == "cancelled":
            orm_execution.cancelled_at = now

        orm_execution.next_retry_at = (
            now + timedelta(seconds=60)
        )

        with pytest.raises(
            ValidationError,
            match="next_retry_at is only allowed",
        ):
            WorkflowExecutionResponse.model_validate(
                orm_execution
            )


# ============================================================
# Execution timestamp lifecycle tests
# ============================================================


class TestExecutionTimestampLifecycle:

    def test_running_requires_start_time(self, orm_execution):
        orm_execution.status = "running"

        with pytest.raises(
            ValidationError,
            match="Running execution requires started_at",
        ):
            WorkflowExecutionResponse.model_validate(
                orm_execution
            )

    @pytest.mark.parametrize(
        "status",
        ["completed", "failed", "cancelled", "timed_out"],
    )
    def test_terminal_requires_finish_time(
        self, orm_execution, status
    ):
        orm_execution.status = status

        orm_execution.started_at = (
            orm_execution.created_at
        )

        with pytest.raises(
            ValidationError,
            match="Terminal execution requires finished_at",
        ):
            WorkflowExecutionResponse.model_validate(
                orm_execution
            )

    def test_cancelled_requires_cancel_time(
        self, orm_execution
    ):
        orm_execution.status = "cancelled"

        orm_execution.finished_at = (
            orm_execution.created_at
        )

        with pytest.raises(
            ValidationError,
            match="Cancelled execution requires cancelled_at",
        ):
            WorkflowExecutionResponse.model_validate(
                orm_execution
            )

    @pytest.mark.parametrize(
        "status",
        [
            "pending",
            "running",
            "completed",
            "retrying",
            "failed",
            "timed_out",
        ],
    )
    def test_cancel_timestamp_forbidden(
        self, orm_execution, status
    ):
        now = orm_execution.created_at

        orm_execution.status = status
        orm_execution.started_at = now
        orm_execution.cancelled_at = now

        if status in {
            "completed",
            "failed",
            "timed_out",
        }:
            orm_execution.finished_at = now

        if status == "retrying":
            orm_execution.next_retry_at = (
                now + timedelta(seconds=60)
            )

        with pytest.raises(
            ValidationError,
            match="cancelled_at is only allowed",
        ):
            WorkflowExecutionResponse.model_validate(
                orm_execution
            )

    def test_finish_before_start_rejected(
        self, orm_execution
    ):
        now = orm_execution.created_at

        orm_execution.status = "completed"
        orm_execution.started_at = now

        orm_execution.finished_at = (
            now - timedelta(seconds=1)
        )

        with pytest.raises(
            ValidationError,
            match="finished_at cannot precede started_at",
        ):
            WorkflowExecutionResponse.model_validate(
                orm_execution
            )

    def test_cancel_before_start_rejected(
        self, orm_execution
    ):
        now = orm_execution.created_at

        orm_execution.status = "cancelled"
        orm_execution.started_at = now
        orm_execution.finished_at = now

        orm_execution.cancelled_at = (
            now - timedelta(seconds=1)
        )

        with pytest.raises(
            ValidationError,
            match="cancelled_at cannot precede started_at",
        ):
            WorkflowExecutionResponse.model_validate(
                orm_execution
            )

    def test_equal_start_and_finish_allowed(
        self, orm_execution
    ):
        now = orm_execution.created_at

        orm_execution.status = "completed"
        orm_execution.started_at = now
        orm_execution.finished_at = now
        orm_execution.duration_ms = 0

        response = WorkflowExecutionResponse.model_validate(
            orm_execution
        )

        assert response.started_at == response.finished_at

    def test_cancel_before_execution_starts(
        self, orm_execution
    ):
        now = orm_execution.created_at

        orm_execution.status = "cancelled"
        orm_execution.started_at = None
        orm_execution.finished_at = now
        orm_execution.cancelled_at = now

        response = WorkflowExecutionResponse.model_validate(
            orm_execution
        )

        assert response.started_at is None

        assert response.status == (
            WorkflowExecutionStatus.CANCELLED
        )


# ============================================================
# Execution filtering tests
# ============================================================


class TestWorkflowExecutionFilter:

    def test_default_filters(self):
        filters = WorkflowExecutionFilter()

        assert filters.limit == 20
        assert filters.offset == 0
        assert filters.sort_by == "created_at"

    def test_combined_filters(self):
        workflow_id = uuid.uuid4()

        filters = WorkflowExecutionFilter(
            workflow_id=workflow_id,
            workflow_version=2,
            status="completed",
            trigger_type="manual",
            min_attempt=1,
            max_attempt=4,
            min_duration_ms=0,
            max_duration_ms=10000,
            limit=50,
        )

        assert filters.workflow_id == workflow_id
        assert filters.workflow_version == 2
        assert filters.min_attempt == 1
        assert filters.max_attempt == 4
        assert filters.limit == 50

    @pytest.mark.parametrize(
        "minimum, maximum",
        [
            (1, 1),
            (1, 11),
            (5, 10),
            (None, 11),
            (1, None),
        ],
    )
    def test_valid_attempt_ranges(self, minimum, maximum):
        filters = WorkflowExecutionFilter(
            min_attempt=minimum,
            max_attempt=maximum,
        )

        assert filters.min_attempt == minimum
        assert filters.max_attempt == maximum

    @pytest.mark.parametrize(
        "minimum, maximum",
        [
            (0, 0),
            (0, 1000),
            (1000, 10000),
            (None, 1000),
            (1000, None),
        ],
    )
    def test_valid_duration_ranges(self, minimum, maximum):
        filters = WorkflowExecutionFilter(
            min_duration_ms=minimum,
            max_duration_ms=maximum,
        )

        assert filters.min_duration_ms == minimum
        assert filters.max_duration_ms == maximum

    def test_valid_creation_date_range(self):
        now = datetime.now(timezone.utc)

        filters = WorkflowExecutionFilter(
            created_from=now,
            created_to=now + timedelta(days=1),
        )

        assert filters.created_from == now

    def test_reversed_creation_date_range(self):
        now = datetime.now(timezone.utc)

        with pytest.raises(
            ValidationError,
            match="Invalid creation date range",
        ):
            WorkflowExecutionFilter(
                created_from=now,
                created_to=now - timedelta(days=1),
            )

    @pytest.mark.parametrize(
        "field",
        [
            "workflow_version",
            "status",
            "attempt",
            "duration_ms",
            "started_at",
            "finished_at",
            "next_retry_at",
            "created_at",
            "updated_at",
        ],
    )
    def test_allowed_sort_fields(self, field):
        filters = WorkflowExecutionFilter(
            sort_by=field
        )

        assert filters.sort_by == field

    @pytest.mark.parametrize(
        "data",
        [
            {"workflow_id": "invalid"},
            {"workflow_version": 0},
            {"status": "unknown"},
            {"trigger_type": "unknown"},
            {"min_attempt": 0},
            {"max_attempt": 0},
            {"min_attempt": 12},
            {"max_attempt": 12},
            {"min_attempt": 5, "max_attempt": 2},
            {"min_duration_ms": -1},
            {"max_duration_ms": -1},
            {
                "min_duration_ms": 1000,
                "max_duration_ms": 100,
            },
            {"sort_by": "workflow_snapshot"},
            {"sort_by": "input_data"},
            {"sort_by": "output_data"},
            {"sort_by": "error_details"},
            {"sort_order": "invalid"},
            {"limit": 0},
            {"limit": 101},
            {"offset": -1},
            {"created_from": "2027-01-01T00:00:00"},
        ],
    )
    def test_invalid_filters(self, data):
        with pytest.raises(ValidationError):
            WorkflowExecutionFilter(**data)


# ============================================================
# Pagination tests
# ============================================================


class TestWorkflowExecutionListResponse:

    def test_empty_response(self):
        response = WorkflowExecutionListResponse(
            items=[],
            pagination=PaginationMeta(
                total=0,
                limit=20,
                offset=0,
            ),
        )

        assert response.items == []
        assert response.pagination.total_pages == 0

    def test_populated_response(self, orm_execution):
        execution = WorkflowExecutionResponse.model_validate(
            orm_execution
        )

        response = WorkflowExecutionListResponse(
            items=[execution],
            pagination=PaginationMeta(
                total=1,
                limit=20,
                offset=0,
            ),
        )

        assert len(response.items) == 1
        assert response.items[0].id == orm_execution.id

    def test_sensitive_values_excluded(self, orm_execution):
        execution = WorkflowExecutionResponse.model_validate(
            orm_execution
        )

        response = WorkflowExecutionListResponse(
            items=[execution],
            pagination=PaginationMeta(
                total=1,
                limit=20,
                offset=0,
            ),
        )

        serialized = response.model_dump_json()

        assert "example-trigger-secret" not in serialized
        assert "example-input-secret" not in serialized
        assert "example-output-secret" not in serialized
        assert "example-error-secret" not in serialized


# ============================================================
# PostgreSQL numerical boundary regression tests
# ============================================================


class TestWorkflowExecutionNumericBoundaries:

    MAX_INTEGER = 2_147_483_647
    MAX_BIGINT = 9_223_372_036_854_775_807

    @pytest.mark.parametrize(
        "version",
        [1, 2_147_483_647],
    )
    def test_valid_workflow_version_filter(self, version):
        filters = WorkflowExecutionFilter(
            workflow_version=version,
        )

        assert filters.workflow_version == version

    @pytest.mark.parametrize(
        "version",
        [0, -1, 2_147_483_648, 10**30],
    )
    def test_invalid_workflow_version_filter(self, version):
        with pytest.raises(ValidationError):
            WorkflowExecutionFilter(
                workflow_version=version,
            )

    @pytest.mark.parametrize(
        "field",
        ["min_duration_ms", "max_duration_ms"],
    )
    @pytest.mark.parametrize(
        "duration",
        [0, 1, 9_223_372_036_854_775_807],
    )
    def test_valid_duration_boundaries(
        self, field, duration
    ):
        filters = WorkflowExecutionFilter(
            **{field: duration}
        )

        assert getattr(filters, field) == duration

    @pytest.mark.parametrize(
        "field",
        ["min_duration_ms", "max_duration_ms"],
    )
    @pytest.mark.parametrize(
        "duration",
        [-1, 9_223_372_036_854_775_808, 10**30],
    )
    def test_invalid_duration_boundaries(
        self, field, duration
    ):
        with pytest.raises(ValidationError):
            WorkflowExecutionFilter(
                **{field: duration}
            )

    def test_maximum_duration_range(self):
        filters = WorkflowExecutionFilter(
            min_duration_ms=0,
            max_duration_ms=self.MAX_BIGINT,
        )

        assert filters.min_duration_ms == 0
        assert filters.max_duration_ms == self.MAX_BIGINT

    def test_creation_version_upper_boundary(self):
        field = WorkflowExecutionCreate.model_fields[
            "workflow_version"
        ]

        assert any(
            getattr(metadata, "le", None)
            == self.MAX_INTEGER
            for metadata in field.metadata
        )

    def test_response_version_upper_boundary(self):
        field = WorkflowExecutionResponse.model_fields[
            "workflow_version"
        ]

        assert any(
            getattr(metadata, "le", None)
            == self.MAX_INTEGER
            for metadata in field.metadata
        )

    def test_response_duration_upper_boundary(self):
        field = WorkflowExecutionResponse.model_fields[
            "duration_ms"
        ]

        assert any(
            getattr(metadata, "le", None)
            == self.MAX_BIGINT
            for metadata in field.metadata
        )
