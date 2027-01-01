
import uuid
from enum import Enum
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    Field,
    StrictInt,
    StringConstraints,
    model_validator,
)

from app.schemas.json_types import (
    SafeJsonObject,
)

from app.schemas.limits import MAX_INTEGER, MAX_BIGINT

from pydantic import AfterValidator

from app.schemas.text_types import validate_database_text

from app.schemas.common import (
    PaginatedResponse,
    PaginationParams,
    RequestSchema,
    SortParams,
    TimestampSchema,
)

from app.schemas.workflow import (
    WorkflowDefinition,
    WorkflowTriggerType,
)


# ============================================================
# Reusable validation types
# ============================================================


ExecutionData = SafeJsonObject


ExecutionIdempotencyKey = Annotated[str, StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=255,
    ), AfterValidator(validate_database_text)]


# ============================================================
# Workflow execution lifecycle
# ============================================================


class WorkflowExecutionStatus(str, Enum):

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    RETRYING = "retrying"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"


TERMINAL_EXECUTION_STATUSES = frozenset({
    WorkflowExecutionStatus.COMPLETED,
    WorkflowExecutionStatus.FAILED,
    WorkflowExecutionStatus.CANCELLED,
    WorkflowExecutionStatus.TIMED_OUT,
})


# ============================================================
# Historical workflow snapshot
# ============================================================


class WorkflowSnapshot(RequestSchema):
    """
    Configuration captured when an execution
    is registered.

    The service must preserve the snapshot
    throughout the execution lifecycle.
    """

    definition: WorkflowDefinition

    trigger_config: ExecutionData = Field(
        repr=False,
    )

    settings: ExecutionData = Field(
        repr=False,
    )


# ============================================================
# Public manual execution request
# ============================================================


class WorkflowExecutionRequest(RequestSchema):
    """
    Public request to execute an existing workflow.

    The workflow ID is supplied through the API path.
    """

    input_data: ExecutionData = Field(
        default_factory=dict,
        repr=False,
    )

    idempotency_key: ExecutionIdempotencyKey | None = None


# ============================================================
# Internal execution creation
# ============================================================


class WorkflowExecutionCreate(RequestSchema):
    """
    Internal execution registration contract.

    Workflow configuration must be obtained from
    the authorized parent workflow.
    """

    workflow_id: uuid.UUID

    workflow_version: StrictInt = Field(
        ge=1,
        le=MAX_INTEGER,
    )

    workflow_snapshot: WorkflowSnapshot = Field(
        repr=False,
    )

    trigger_type: WorkflowTriggerType

    trigger_payload: ExecutionData = Field(
        default_factory=dict,
        repr=False,
    )

    idempotency_key: ExecutionIdempotencyKey | None = None

    max_retries: StrictInt = Field(
        ge=0,
        le=10,
    )

    timeout_seconds: StrictInt = Field(
        ge=1,
        le=86400,
    )

    input_data: ExecutionData = Field(
        default_factory=dict,
        repr=False,
    )


# ============================================================
# Workflow execution response
# ============================================================


class WorkflowExecutionResponse(TimestampSchema):
    """
    Safe execution summary.

    Raw snapshots, inputs, outputs and error
    details are excluded from the basic response.
    """

    id: uuid.UUID

    workflow_id: uuid.UUID

    workflow_version: int = Field(
        ge=1,
        le=MAX_INTEGER,
    )

    trigger_type: WorkflowTriggerType

    status: WorkflowExecutionStatus

    attempt: int = Field(
        ge=1,
        le=MAX_INTEGER,
    )

    max_retries: int = Field(
        ge=0,
        le=10,
    )

    timeout_seconds: int = Field(
        ge=1,
        le=86400,
    )

    duration_ms: int | None = Field(
        ge=0,
        le=MAX_BIGINT,
    )

    next_retry_at: AwareDatetime | None

    started_at: AwareDatetime | None

    finished_at: AwareDatetime | None

    cancelled_at: AwareDatetime | None

    @model_validator(mode="after")
    def validate_lifecycle(self) -> Self:

        # Retry limit validation.

        if self.attempt > self.max_retries + 1:
            raise ValueError(
                "Attempt exceeds the allowed retry limit."
            )

        # Running executions require a start time.

        if (
            self.status == WorkflowExecutionStatus.RUNNING
            and self.started_at is None
        ):
            raise ValueError(
                "Running execution requires started_at."
            )

        # Terminal executions require a finish time.

        if (
            self.status in TERMINAL_EXECUTION_STATUSES
            and self.finished_at is None
        ):
            raise ValueError(
                "Terminal execution requires finished_at."
            )

        # Retrying executions require a retry timestamp
        # and at least one remaining retry.

        if self.status == WorkflowExecutionStatus.RETRYING:

            if self.next_retry_at is None:
                raise ValueError(
                    "Retrying execution requires next_retry_at."
                )

            if self.attempt > self.max_retries:
                raise ValueError(
                    "No remaining retries are available."
                )

        elif self.next_retry_at is not None:

            raise ValueError(
                "next_retry_at is only allowed "
                "for retrying executions."
            )

        # Cancellation timestamp consistency.

        if self.status == WorkflowExecutionStatus.CANCELLED:

            if self.cancelled_at is None:
                raise ValueError(
                    "Cancelled execution requires cancelled_at."
                )

        elif self.cancelled_at is not None:

            raise ValueError(
                "cancelled_at is only allowed "
                "for cancelled executions."
            )

        # Timestamp ordering.

        if (
            self.started_at is not None
            and self.finished_at is not None
            and self.finished_at < self.started_at
        ):
            raise ValueError(
                "finished_at cannot precede started_at."
            )

        if (
            self.started_at is not None
            and self.cancelled_at is not None
            and self.cancelled_at < self.started_at
        ):
            raise ValueError(
                "cancelled_at cannot precede started_at."
            )

        return self


# ============================================================
# Workflow execution filtering
# ============================================================


class WorkflowExecutionFilter(
    PaginationParams,
    SortParams,
):
    """
    Search and filter workflow execution history.
    """

    workflow_id: uuid.UUID | None = None

    workflow_version: int | None = Field(
        default=None,
        ge=1,
        le=MAX_INTEGER,
    )

    trigger_type: WorkflowTriggerType | None = None

    status: WorkflowExecutionStatus | None = None

    min_attempt: int | None = Field(
        default=None,
        ge=1,
        le=11,
    )

    max_attempt: int | None = Field(
        default=None,
        ge=1,
        le=11,
    )

    min_duration_ms: int | None = Field(
        default=None,
        ge=0,
        le=MAX_BIGINT,
    )

    max_duration_ms: int | None = Field(
        default=None,
        ge=0,
        le=MAX_BIGINT,
    )

    created_from: AwareDatetime | None = None

    created_to: AwareDatetime | None = None

    sort_by: Literal[
        "workflow_version",
        "status",
        "attempt",
        "duration_ms",
        "started_at",
        "finished_at",
        "next_retry_at",
        "created_at",
        "updated_at",
    ] = "created_at"

    @model_validator(mode="after")
    def validate_ranges(self) -> Self:

        ranges = [
            (
                "attempt",
                self.min_attempt,
                self.max_attempt,
            ),
            (
                "duration",
                self.min_duration_ms,
                self.max_duration_ms,
            ),
            (
                "creation date",
                self.created_from,
                self.created_to,
            ),
        ]

        for name, minimum, maximum in ranges:

            if (
                minimum is not None
                and maximum is not None
                and minimum > maximum
            ):
                raise ValueError(
                    f"Invalid {name} range."
                )

        return self


# ============================================================
# Paginated execution history
# ============================================================


class WorkflowExecutionListResponse(
    PaginatedResponse[WorkflowExecutionResponse]
):
    """
    Paginated collection of workflow executions.
    """
