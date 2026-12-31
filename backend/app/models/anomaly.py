import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Anomaly(Base):
    """
    An anomaly detected within a dataset
    or an individual data record.
    """

    __tablename__ = "anomalies"

    __table_args__ = (
        ForeignKeyConstraint(
            ["dataset_id", "data_record_id"],
            ["data_records.dataset_id", "data_records.id"],
            name="fk_anomalies_dataset_record",
            ondelete="SET NULL (data_record_id)",
        ),
        CheckConstraint(
            "anomaly_score >= 0 AND anomaly_score <= 1",
            name="ck_anomalies_score_range",
        ),
        CheckConstraint(
            "severity IN "
            "('low', 'medium', 'high', 'critical')",
            name="ck_anomalies_severity",
        ),
        CheckConstraint(
            "status IN "
            "('open', 'acknowledged', 'resolved', 'dismissed')",
            name="ck_anomalies_status",
        ),
        Index(
            "ix_anomalies_dataset_detected_at",
            "dataset_id",
            "detected_at",
        ),
        Index(
            "ix_anomalies_dataset_severity",
            "dataset_id",
            "severity",
        ),
        Index(
            "ix_anomalies_dataset_status",
            "dataset_id",
            "status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "datasets.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    data_record_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
        index=True,
    )

    anomaly_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    algorithm: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    anomaly_score: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )

    severity: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    details: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        default="open",
        server_default=text("'open'"),
        nullable=False,
    )

    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    resolved_at: Mapped[datetime | None] = mapped_column(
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
            f"<Anomaly(id={self.id}, "
            f"severity={self.severity}, "
            f"score={self.anomaly_score}, "
            f"status={self.status})>"
        )