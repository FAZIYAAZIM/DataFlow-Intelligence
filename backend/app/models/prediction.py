
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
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


class Prediction(Base):
    """
    Stores predictive intelligence results generated
    for a dataset by machine learning algorithms.
    """

    __tablename__ = "predictions"

    __table_args__ = (
        # Supported prediction categories
        CheckConstraint(
            "prediction_type IN ("
            "'forecasting', "
            "'classification', "
            "'regression', "
            "'anomaly_risk', "
            "'trend_prediction'"
            ")",
            name="ck_predictions_type",
        ),

        # Supported lifecycle states
        CheckConstraint(
            "status IN ("
            "'pending', "
            "'running', "
            "'completed', "
            "'failed', "
            "'evaluated'"
            ")",
            name="ck_predictions_status",
        ),

        # Confidence score must be between 0 and 1
        CheckConstraint(
            "confidence_score IS NULL OR "
            "(confidence_score >= 0 "
            "AND confidence_score <= 1)",
            name="ck_predictions_confidence",
        ),

        # Processing duration cannot be negative
        CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_predictions_duration",
        ),

        # Required textual fields cannot be blank
        CheckConstraint(
            "length(btrim(target_field)) > 0",
            name="ck_predictions_target_not_empty",
        ),
        CheckConstraint(
            "length(btrim(model_name)) > 0",
            name="ck_predictions_model_name_not_empty",
        ),
        CheckConstraint(
            "length(btrim(model_version)) > 0",
            name="ck_predictions_model_version_not_empty",
        ),
        CheckConstraint(
            "length(btrim(algorithm)) > 0",
            name="ck_predictions_algorithm_not_empty",
        ),

        # JSONB structure validation
        CheckConstraint(
            "jsonb_typeof(input_data) = 'object'",
            name="ck_predictions_input_object",
        ),
        CheckConstraint(
            "prediction_result IS NULL OR "
            "jsonb_typeof(prediction_result) = 'object'",
            name="ck_predictions_result_object",
        ),
        CheckConstraint(
            "actual_result IS NULL OR "
            "jsonb_typeof(actual_result) = 'object'",
            name="ck_predictions_actual_object",
        ),
        CheckConstraint(
            "jsonb_typeof(metrics) = 'object'",
            name="ck_predictions_metrics_object",
        ),
        CheckConstraint(
            "jsonb_typeof(model_parameters) = 'object'",
            name="ck_predictions_parameters_object",
        ),
        CheckConstraint(
            "jsonb_typeof(metadata_info) = 'object'",
            name="ck_predictions_metadata_object",
        ),

        # Completed predictions must contain results
        CheckConstraint(
            "status NOT IN ('completed', 'evaluated') OR "
            "prediction_result IS NOT NULL",
            name="ck_predictions_completed_result",
        ),

        # Successful predictions require generation time
        CheckConstraint(
            "status NOT IN ('completed', 'evaluated') OR "
            "generated_at IS NOT NULL",
            name="ck_predictions_completed_generated",
        ),

        # Failed predictions require an error message
        CheckConstraint(
            "status <> 'failed' OR "
            "(error_message IS NOT NULL AND "
            "length(btrim(error_message)) > 0)",
            name="ck_predictions_failed_error",
        ),

        # Evaluated predictions require actual outcomes
        CheckConstraint(
            "status <> 'evaluated' OR "
            "actual_result IS NOT NULL",
            name="ck_predictions_evaluated_actual",
        ),

        # Evaluated predictions require evaluation time
        CheckConstraint(
            "status <> 'evaluated' OR "
            "evaluated_at IS NOT NULL",
            name="ck_predictions_evaluated_timestamp",
        ),

        # Evaluation cannot precede result generation
        CheckConstraint(
            "evaluated_at IS NULL OR "
            "(generated_at IS NOT NULL AND "
            "evaluated_at >= generated_at)",
            name="ck_predictions_evaluation_time",
        ),

        # Generation cannot precede record creation
        CheckConstraint(
            "generated_at IS NULL OR "
            "generated_at >= created_at",
            name="ck_predictions_generation_time",
        ),

        # Query performance indexes
        Index(
            "ix_predictions_dataset_created_at",
            "dataset_id",
            "created_at",
        ),
        Index(
            "ix_predictions_dataset_status",
            "dataset_id",
            "status",
        ),
        Index(
            "ix_predictions_dataset_type",
            "dataset_id",
            "prediction_type",
        ),
        Index(
            "ix_predictions_dataset_target_time",
            "dataset_id",
            "target_field",
            "prediction_timestamp",
        ),
        Index(
            "ix_predictions_status_created_at",
            "status",
            "created_at",
        ),
    )

    # Primary identifier
    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # Dataset relationship
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "datasets.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    # Prediction category
    prediction_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    # Variable being predicted
    target_field: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    # Machine learning model information
    model_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    model_version: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    algorithm: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    # Prediction lifecycle status
    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        server_default=text("'pending'"),
        nullable=False,
    )

    # Input features
    input_data: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )

    # Generated prediction output
    prediction_result: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True),
        nullable=True,
    )

    # Actual observed outcome
    actual_result: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True),
        nullable=True,
    )

    # Optional confidence measure
    confidence_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # Evaluation and performance metrics
    metrics: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )

    # Machine learning configuration
    model_parameters: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )

    # Additional prediction metadata
    metadata_info: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )

    # Processing failure details
    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # Processing duration in milliseconds
    duration_ms: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )

    # Time for which the prediction is generated
    prediction_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Time at which prediction generation completed
    generated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Time at which the prediction was evaluated
    evaluated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Record creation timestamp
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Record modification timestamp
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    def __repr__(self) -> str:
        return (
            f"<Prediction("
            f"id={self.id}, "
            f"dataset_id={self.dataset_id}, "
            f"prediction_type={self.prediction_type}, "
            f"target_field={self.target_field}, "
            f"status={self.status}"
            f")>"
        )
