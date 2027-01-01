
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


AnomalyType = Annotated[str, StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=50,
    ), AfterValidator(validate_database_text)]


AlgorithmName = Annotated[str, StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=100,
    ), AfterValidator(validate_database_text)]


AnomalyTitle = Annotated[str, StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=200,
    ), AfterValidator(validate_database_text)]


AnomalyDescription = Annotated[str, StringConstraints(
        strip_whitespace=True,
        max_length=5000,
    ), AfterValidator(validate_database_text)]


AnomalyScore = Annotated[
    float,
    Field(
        ge=0.0,
        le=1.0,
        allow_inf_nan=False,
    ),
]


AnomalyDetails = SafeJsonObject


# ============================================================
# Anomaly severity
# ============================================================


class AnomalySeverity(str, Enum):
    """
    Supported anomaly severity levels.
    """

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


# ============================================================
# Anomaly status
# ============================================================


class AnomalyStatus(str, Enum):
    """
    Supported anomaly lifecycle states.
    """

    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


# ============================================================
# Base anomaly schema
# ============================================================


class AnomalyBase(RequestSchema):
    """
    Shared anomaly detection fields.
    """

    anomaly_type: AnomalyType

    algorithm: AlgorithmName

    anomaly_score: AnomalyScore

    severity: AnomalySeverity

    title: AnomalyTitle

    description: AnomalyDescription | None = None

    details: AnomalyDetails = Field(
        default_factory=dict,
    )


# ============================================================
# Anomaly creation
# ============================================================


class AnomalyCreate(AnomalyBase):
    """
    Internal request contract for registering
    a detected anomaly.

    Dataset and record relationships must be
    verified by the service layer.
    """

    dataset_id: uuid.UUID

    data_record_id: uuid.UUID | None = None


# ============================================================
# Anomaly update
# ============================================================


class AnomalyUpdate(RequestSchema):
    """
    Modify descriptive anomaly information.

    Detection evidence and lifecycle timestamps
    cannot be modified through this schema.
    """

    title: AnomalyTitle | None = None

    description: AnomalyDescription | None = None

    @model_validator(mode="after")
    def validate_update(self) -> Self:

        if not self.model_fields_set:
            raise ValueError(
                "At least one field must be provided."
            )

        if (
            "title" in self.model_fields_set
            and self.title is None
        ):
            raise ValueError(
                "Title cannot be null."
            )

        return self


# ============================================================
# Anomaly status update
# ============================================================


class AnomalyStatusUpdate(RequestSchema):
    """
    Request an anomaly lifecycle transition.

    The service layer must validate the transition
    and maintain lifecycle timestamps.
    """

    status: Literal[
        AnomalyStatus.ACKNOWLEDGED,
        AnomalyStatus.RESOLVED,
        AnomalyStatus.DISMISSED,
    ]


# ============================================================
# Anomaly response
# ============================================================


class AnomalyResponse(TimestampSchema):
    """
    Serialized anomaly information.
    """

    id: uuid.UUID

    dataset_id: uuid.UUID

    data_record_id: uuid.UUID | None

    anomaly_type: str

    algorithm: str

    anomaly_score: AnomalyScore

    severity: AnomalySeverity

    title: str

    description: str | None

    details: AnomalyDetails

    status: AnomalyStatus

    detected_at: AwareDatetime

    acknowledged_at: AwareDatetime | None

    resolved_at: AwareDatetime | None


# ============================================================
# Anomaly filtering
# ============================================================


class AnomalyFilter(PaginationParams, SortParams):
    """
    Search, filter, sort and paginate anomalies.
    """

    dataset_id: uuid.UUID | None = None

    data_record_id: uuid.UUID | None = None

    anomaly_type: AnomalyType | None = None

    algorithm: AlgorithmName | None = None

    severity: AnomalySeverity | None = None

    status: AnomalyStatus | None = None

    min_score: AnomalyScore | None = None

    max_score: AnomalyScore | None = None

    detected_from: AwareDatetime | None = None

    detected_to: AwareDatetime | None = None

    search: AnomalyTitle | None = None

    sort_by: Literal[
        "anomaly_score",
        "severity",
        "status",
        "detected_at",
        "created_at",
        "updated_at",
    ] = "detected_at"

    @model_validator(mode="after")
    def validate_ranges(self) -> Self:

        if (
            self.min_score is not None
            and self.max_score is not None
            and self.min_score > self.max_score
        ):
            raise ValueError(
                "Minimum anomaly score cannot exceed "
                "maximum anomaly score."
            )

        if (
            self.detected_from is not None
            and self.detected_to is not None
            and self.detected_from > self.detected_to
        ):
            raise ValueError(
                "detected_from cannot exceed detected_to."
            )

        return self


# ============================================================
# Paginated anomaly response
# ============================================================


class AnomalyListResponse(
    PaginatedResponse[AnomalyResponse]
):
    """
    Paginated collection of detected anomalies.
    """
