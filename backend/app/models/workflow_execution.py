
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class WorkflowExecution(Base):
    """
    Individual execution of an automation workflow.

    Stores historical workflow configuration, execution
    status, retry information, results, errors, and
    execution timestamps.
    """

    __tablename__ = "workflow_executions"

    __table_args__ = (
        # Idempotency
        UniqueConstraint(
            "workflow_id",
            "idempotency_key",
            name="uq_workflow_executions_idempotency",
        ),

        # Execution lifecycle
        CheckConstraint(
            "status IN ("
            "'pending', "
            "'running', "
            "'completed', "
            "'retrying', "
            "'failed', "
            "'cancelled', "
            "'timed_out'"
            ")",
            name="ck_workflow_executions_status",
        ),

        # Trigger validation
        CheckConstraint(
            "trigger_type IN ("
            "'manual', "
            "'schedule', "
            "'data_ingested', "
            "'anomaly_detected', "
            "'webhook'"
            ")",
            name="ck_workflow_executions_trigger_type",
        ),

        # Version validation
        CheckConstraint(
            "workflow_version >= 1",
            name="ck_workflow_executions_version",
        ),

        # Retry validation
        CheckConstraint(
            "attempt >= 1",
            name="ck_workflow_executions_attempt",
        ),
        CheckConstraint(
            "max_retries >= 0 AND max_retries <= 10",
            name="ck_workflow_executions_max_retries",
        ),
        CheckConstraint(
            "attempt <= max_retries + 1",
            name="ck_workflow_executions_attempt_limit",
        ),

        # Timeout and duration validation
        CheckConstraint(
            "timeout_seconds >= 1 "
            "AND timeout_seconds <= 86400",
            name="ck_workflow_executions_timeout",
        ),
        CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_workflow_executions_duration",
        ),

        # JSONB integrity
        CheckConstraint(
            "jsonb_typeof(workflow_snapshot) = 'object'",
            name="ck_workflow_executions_snapshot_object",
        ),
        CheckConstraint(
            "jsonb_typeof(trigger_payload) = 'object'",
            name="ck_workflow_executions_trigger_payload_object",
        ),
        CheckConstraint(
            "jsonb_typeof(input_data) = 'object'",
            name="ck_workflow_executions_input_object",
        ),
        CheckConstraint(
            "jsonb_typeof(output_data) = 'object'",
            name="ck_workflow_executions_output_object",
        ),
        CheckConstraint(
            "jsonb_typeof(step_results) = 'array'",
            name="ck_workflow_executions_step_results_array",
        ),
        CheckConstraint(
            "jsonb_typeof(error_details) = 'object'",
            name="ck_workflow_executions_error_details_object",
        ),

        # Timestamp consistency
        CheckConstraint(
            "finished_at IS NULL "
            "OR started_at IS NULL "
            "OR finished_at >= started_at",
            name="ck_workflow_executions_finish_time",
        ),
        CheckConstraint(
            "cancelled_at IS NULL "
            "OR started_at IS NULL "
            "OR cancelled_at >= started_at",
            name="ck_workflow_executions_cancel_time",
        ),

        # Additional execution integrity

        CheckConstraint(
            "idempotency_key IS NULL "
            "OR length(btrim(idempotency_key)) > 0",
            name="ck_workflow_executions_idempotency_not_empty",
        ),

        CheckConstraint(
            "workflow_snapshot ? 'definition' "
            "AND workflow_snapshot ? 'trigger_config' "
            "AND workflow_snapshot ? 'settings' "
            "AND jsonb_typeof("
            "workflow_snapshot -> 'definition'"
            ") = 'object' "
            "AND jsonb_typeof("
            "workflow_snapshot -> 'trigger_config'"
            ") = 'object' "
            "AND jsonb_typeof("
            "workflow_snapshot -> 'settings'"
            ") = 'object'",
            name="ck_workflow_executions_snapshot_structure",
        ),

        CheckConstraint(
            "status <> 'running' "
            "OR started_at IS NOT NULL",
            name="ck_workflow_executions_running_started",
        ),

        CheckConstraint(
            "status NOT IN ("
            "'completed', 'failed', 'cancelled', 'timed_out'"
            ") OR finished_at IS NOT NULL",
            name="ck_workflow_executions_terminal_finished",
        ),

        CheckConstraint(
            "(status = 'retrying' "
            "AND next_retry_at IS NOT NULL) "
            "OR "
            "(status <> 'retrying' "
            "AND next_retry_at IS NULL)",
            name="ck_workflow_executions_retry_schedule",
        ),

        CheckConstraint(
            "status <> 'retrying' "
            "OR attempt <= max_retries",
            name="ck_workflow_executions_retry_available",
        ),

        CheckConstraint(
            "(status = 'cancelled' "
            "AND cancelled_at IS NOT NULL) "
            "OR "
            "(status <> 'cancelled' "
            "AND cancelled_at IS NULL)",
            name="ck_workflow_executions_cancelled_timestamp",
        ),
        # Query optimization
        Index(
            "ix_workflow_executions_workflow_created_at",
            "workflow_id",
            "created_at",
        ),
        Index(
            "ix_workflow_executions_workflow_status",
            "workflow_id",
            "status",
        ),
        Index(
            "ix_workflow_executions_status_created_at",
            "status",
            "created_at",
        ),
        Index(
            "ix_workflow_executions_status_next_retry_at",
            "status",
            "next_retry_at",
        ),
    )

    # ========================================================
    # Identity and Parent Workflow
    # ========================================================

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    workflow_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "workflows.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    # ========================================================
    # Historical Workflow Configuration
    # ========================================================

    workflow_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    workflow_snapshot: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
    )

    # ========================================================
    # Trigger Information
    # ========================================================

    trigger_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    trigger_payload: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )

    idempotency_key: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    # ========================================================
    # Execution Lifecycle
    # ========================================================

    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        server_default=text("'pending'"),
        nullable=False,
    )

    attempt: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
    )

    max_retries: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    timeout_seconds: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    # ========================================================
    # Execution Data
    # ========================================================

    input_data: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )

    output_data: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )

    step_results: Mapped[list] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )

    # ========================================================
    # Error Reporting
    # ========================================================

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    error_details: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )

    # ========================================================
    # Performance and Retry Scheduling
    # ========================================================

    duration_ms: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )

    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # ========================================================
    # Execution Timestamps
    # ========================================================

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    def __repr__(self) -> str:
        return (
            f"<WorkflowExecution("
            f"id={self.id}, "
            f"workflow_id={self.workflow_id}, "
            f"workflow_version={self.workflow_version}, "
            f"status={self.status}, "
            f"attempt={self.attempt}"
            f")>"
        )
