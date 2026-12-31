
import uuid
from datetime import datetime

from sqlalchemy import (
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


class Workflow(Base):
    """
    Configurable automation workflow owned by a user.
    """

    __tablename__ = "workflows"

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "name",
            name="uq_workflows_user_name",
        ),
        CheckConstraint(
            "trigger_type IN ("
            "'manual', "
            "'schedule', "
            "'data_ingested', "
            "'anomaly_detected', "
            "'webhook'"
            ")",
            name="ck_workflows_trigger_type",
        ),
        CheckConstraint(
            "status IN ("
            "'draft', "
            "'active', "
            "'paused', "
            "'archived'"
            ")",
            name="ck_workflows_status",
        ),
        CheckConstraint(
            "version >= 1",
            name="ck_workflows_version",
        ),
        CheckConstraint(
            "max_retries >= 0 AND max_retries <= 10",
            name="ck_workflows_max_retries",
        ),
        CheckConstraint(
            "timeout_seconds >= 1 "
            "AND timeout_seconds <= 86400",
            name="ck_workflows_timeout_seconds",
        ),
        CheckConstraint(
            "length(btrim(name)) > 0",
            name="ck_workflows_name_not_empty",
        ),
        CheckConstraint(
            "jsonb_typeof(trigger_config) = 'object'",
            name="ck_workflows_trigger_config_object",
        ),
        CheckConstraint(
            "jsonb_typeof(settings) = 'object'",
            name="ck_workflows_settings_object",
        ),
        CheckConstraint(
            "jsonb_typeof(definition) = 'object'",
            name="ck_workflows_definition_object",
        ),
        CheckConstraint(
            "definition ? 'nodes' "
            "AND definition ? 'edges' "
            "AND jsonb_typeof(definition -> 'nodes') = 'array' "
            "AND jsonb_typeof(definition -> 'edges') = 'array'",
            name="ck_workflows_definition_structure",
        ),
        Index(
            "ix_workflows_user_status",
            "user_id",
            "status",
        ),
        Index(
            "ix_workflows_trigger_status",
            "trigger_type",
            "status",
        ),
        Index(
            "ix_workflows_user_created_at",
            "user_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    trigger_type: Mapped[str] = mapped_column(
        String(30),
        default="manual",
        server_default=text("'manual'"),
        nullable=False,
    )

    trigger_config: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )

    definition: Mapped[dict] = mapped_column(
        JSONB,
        default=lambda: {
            "nodes": [],
            "edges": [],
        },
        server_default=text(
            """'{"nodes": [], "edges": []}'::jsonb"""
        ),
        nullable=False,
    )

    settings: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        default="draft",
        server_default=text("'draft'"),
        nullable=False,
    )

    version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
    )

    max_retries: Mapped[int] = mapped_column(
        Integer,
        default=3,
        server_default=text("3"),
        nullable=False,
    )

    timeout_seconds: Mapped[int] = mapped_column(
        Integer,
        default=300,
        server_default=text("300"),
        nullable=False,
    )

    last_executed_at: Mapped[datetime | None] = mapped_column(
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
            f"<Workflow("
            f"id={self.id}, "
            f"name={self.name!r}, "
            f"trigger_type={self.trigger_type}, "
            f"status={self.status}, "
            f"version={self.version}"
            f")>"
        )
