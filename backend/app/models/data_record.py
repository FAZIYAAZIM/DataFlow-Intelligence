import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DataRecord(Base):
    """
    Individual data record ingested into a dataset.
    """

    __tablename__ = "data_records"

    __table_args__ = (
        CheckConstraint(
            "payload_hash IS NULL OR "
            "payload_hash ~ '^[a-f0-9]{64}$'",
            name="ck_data_records_payload_hash",
        ),
        UniqueConstraint(
            "dataset_id",
            "id",
            name="uq_data_records_dataset_id",
        ),
        UniqueConstraint(
            "dataset_id",
            "idempotency_key",
            name="uq_data_records_dataset_idempotency",
        ),
        CheckConstraint(
            "validation_status IN "
            "('pending', 'valid', 'invalid')",
            name="ck_data_records_validation_status",
        ),

        Index(
            "ix_data_records_dataset_ingested_at",
            "dataset_id",
            "ingested_at",
        ),

        Index(
            "ix_data_records_dataset_event_timestamp",
            "dataset_id",
            "event_timestamp",
        ),

        Index(
            "ix_data_records_dataset_payload_hash",
            "dataset_id",
            "payload_hash",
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

    external_id: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    payload: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
    )

    payload_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )

    idempotency_key: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    validation_status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        server_default=text("'pending'"),
        nullable=False,
    )

    validation_errors: Mapped[list] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )

    event_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    def __repr__(self) -> str:
        return (
            f"<DataRecord(id={self.id}, "
            f"dataset_id={self.dataset_id}, "
            f"validation_status={self.validation_status})>"
        )