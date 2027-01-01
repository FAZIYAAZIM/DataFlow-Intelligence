
import uuid
from enum import Enum
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    Field,
    StringConstraints,
    model_validator,
)

from app.schemas.json_types import (
    SafeJsonObject,
)

from app.schemas.limits import MAX_BIGINT

from pydantic import AfterValidator

from app.schemas.text_types import validate_database_text

from app.schemas.common import (
    PaginatedResponse,
    PaginationParams,
    RequestSchema,
    SortParams,
    TimestampSchema,
)


# ============================================================
# Reusable validation types
# ============================================================


PredictionTarget = Annotated[str, StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=150,
    ), AfterValidator(validate_database_text)]


PredictionModelName = Annotated[str, StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=150,
    ), AfterValidator(validate_database_text)]


PredictionModelVersion = Annotated[str, StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=50,
    ), AfterValidator(validate_database_text)]


PredictionAlgorithm = Annotated[str, StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=100,
    ), AfterValidator(validate_database_text)]


ConfidenceScore = Annotated[
    float,
    Field(
        ge=0.0,
        le=1.0,
        allow_inf_nan=False,
    ),
]


PredictionData = SafeJsonObject


# ============================================================
# Prediction types
# ============================================================


class PredictionType(str, Enum):

    FORECASTING = "forecasting"
    CLASSIFICATION = "classification"
    REGRESSION = "regression"
    ANOMALY_RISK = "anomaly_risk"
    TREND_PREDICTION = "trend_prediction"


# ============================================================
# Prediction lifecycle
# ============================================================


class PredictionStatus(str, Enum):

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    EVALUATED = "evaluated"


# ============================================================
# Base prediction schema
# ============================================================


class PredictionBase(RequestSchema):
    """
    Shared prediction configuration.
    """

    prediction_type: PredictionType

    target_field: PredictionTarget

    input_data: PredictionData = Field(
        default_factory=dict,
        repr=False,
    )

    prediction_timestamp: AwareDatetime | None = None


# ============================================================
# Public prediction request
# ============================================================


class PredictionRequest(PredictionBase):
    """
    Public request for generating a prediction.

    The service selects an authorized model and
    determines its algorithm and version.
    """

    dataset_id: uuid.UUID


# ============================================================
# Internal prediction creation
# ============================================================


class PredictionCreate(PredictionBase):
    """
    Internal prediction registration contract.
    """

    dataset_id: uuid.UUID

    model_name: PredictionModelName

    model_version: PredictionModelVersion

    algorithm: PredictionAlgorithm

    model_parameters: PredictionData = Field(
        default_factory=dict,
        repr=False,
    )

    metadata_info: PredictionData = Field(
        default_factory=dict,
        repr=False,
    )


# ============================================================
# Prediction completion
# ============================================================


class PredictionComplete(RequestSchema):
    """
    Internal contract for recording successful
    machine learning inference.
    """

    prediction_result: PredictionData = Field(
        repr=False,
    )

    confidence_score: ConfidenceScore | None = None

    metrics: PredictionData = Field(
        default_factory=dict,
    )

    duration_ms: int | None = Field(
        default=None,
        ge=0,
        le=MAX_BIGINT,
    )


# ============================================================
# Prediction failure
# ============================================================


class PredictionFailure(RequestSchema):
    """
    Internal contract for recording a failed prediction.
    """

    error_message: Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=5000,
    ),
    AfterValidator(validate_database_text),
] = Field(repr=False)

    duration_ms: int | None = Field(
        default=None,
        ge=0,
        le=MAX_BIGINT,
    )


# ============================================================
# Prediction evaluation
# ============================================================


class PredictionEvaluation(RequestSchema):
    """
    Internal contract for recording actual outcomes
    and computed evaluation metrics.
    """

    actual_result: PredictionData = Field(
        repr=False,
    )

    metrics: PredictionData = Field(
        default_factory=dict,
    )


# ============================================================
# Prediction response
# ============================================================


class PredictionResponse(TimestampSchema):
    """
    Basic prediction summary.

    Raw input, prediction output, actual outcomes,
    model parameters and internal errors are excluded.
    """

    id: uuid.UUID

    dataset_id: uuid.UUID

    prediction_type: PredictionType

    target_field: str

    model_name: str

    model_version: str

    algorithm: str

    status: PredictionStatus

    confidence_score: ConfidenceScore | None

    duration_ms: int | None = Field(
        ge=0,
        le=MAX_BIGINT,
    )

    prediction_timestamp: AwareDatetime | None

    generated_at: AwareDatetime | None

    evaluated_at: AwareDatetime | None

    @model_validator(mode="after")
    def validate_timestamps(self) -> Self:

        successful_statuses = {
            PredictionStatus.COMPLETED,
            PredictionStatus.EVALUATED,
        }

        # Successful predictions require generation time.
        if (
            self.status in successful_statuses
            and self.generated_at is None
        ):
            raise ValueError(
                "Successful prediction requires generated_at."
            )

        # Evaluated predictions require evaluation time.
        if (
            self.status == PredictionStatus.EVALUATED
            and self.evaluated_at is None
        ):
            raise ValueError(
                "Evaluated prediction requires evaluated_at."
            )

        # Evaluation cannot exist without generation.
        if (
            self.evaluated_at is not None
            and self.generated_at is None
        ):
            raise ValueError(
                "evaluated_at requires generated_at."
            )

        # Generation cannot precede creation.
        if (
            self.generated_at is not None
            and self.generated_at < self.created_at
        ):
            raise ValueError(
                "generated_at cannot precede created_at."
            )

        # Evaluation cannot precede generation.
        if (
            self.evaluated_at is not None
            and self.generated_at is not None
            and self.evaluated_at < self.generated_at
        ):
            raise ValueError(
                "evaluated_at cannot precede generated_at."
            )

        return self



# ============================================================
# Internal prediction detail
# ============================================================


class PredictionDetailResponse(PredictionResponse):
    """
    Internal detailed representation.

    Must not be returned directly from a public
    endpoint without authorization and sanitization.
    """

    input_data: PredictionData = Field(
        repr=False,
    )

    prediction_result: PredictionData | None = Field(
        repr=False,
    )

    actual_result: PredictionData | None = Field(
        repr=False,
    )

    metrics: PredictionData

    model_parameters: PredictionData = Field(
        repr=False,
    )

    metadata_info: PredictionData = Field(
        repr=False,
    )

    error_message: str | None = Field(
        repr=False,
    )

    @model_validator(mode="after")
    def validate_results(self) -> Self:

        if self.status in {
            PredictionStatus.COMPLETED,
            PredictionStatus.EVALUATED,
        }:

            if self.prediction_result is None:
                raise ValueError(
                    "Successful prediction requires "
                    "prediction_result."
                )

        if self.status == PredictionStatus.EVALUATED:

            if self.actual_result is None:
                raise ValueError(
                    "Evaluated prediction requires "
                    "actual_result."
                )

        if self.status == PredictionStatus.FAILED:

            if (
                self.error_message is None
                or not self.error_message.strip()
            ):
                raise ValueError(
                    "Failed prediction requires "
                    "a non-empty error message."
                )
        return self


# ============================================================
# Prediction filtering
# ============================================================


class PredictionFilter(
    PaginationParams,
    SortParams,
):
    """
    Search and filter prediction history.
    """

    dataset_id: uuid.UUID | None = None

    prediction_type: PredictionType | None = None

    status: PredictionStatus | None = None

    target_field: PredictionTarget | None = None

    model_name: PredictionModelName | None = None

    model_version: PredictionModelVersion | None = None

    algorithm: PredictionAlgorithm | None = None

    min_confidence: ConfidenceScore | None = None

    max_confidence: ConfidenceScore | None = None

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

    generated_from: AwareDatetime | None = None

    generated_to: AwareDatetime | None = None

    created_from: AwareDatetime | None = None

    created_to: AwareDatetime | None = None

    sort_by: Literal[
        "prediction_type",
        "target_field",
        "model_name",
        "status",
        "confidence_score",
        "duration_ms",
        "prediction_timestamp",
        "generated_at",
        "evaluated_at",
        "created_at",
        "updated_at",
    ] = "created_at"

    @model_validator(mode="after")
    def validate_ranges(self) -> Self:

        ranges = [
            (
                "confidence",
                self.min_confidence,
                self.max_confidence,
            ),
            (
                "duration",
                self.min_duration_ms,
                self.max_duration_ms,
            ),
            (
                "generation date",
                self.generated_from,
                self.generated_to,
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
# Paginated prediction history
# ============================================================


class PredictionListResponse(
    PaginatedResponse[PredictionResponse]
):
    """
    Paginated collection of predictions.
    """
