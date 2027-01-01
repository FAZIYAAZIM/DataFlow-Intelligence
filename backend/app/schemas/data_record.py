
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
    SafeJsonArray,
)

from pydantic import AfterValidator

from app.schemas.text_types import validate_database_text

from app.schemas.common import (
    PaginatedResponse,
    PaginationParams,
    RequestSchema,
    ResponseSchema,
    SortParams,
)


# ============================================================
# Reusable validation types
# ============================================================


ExternalID = Annotated[str, StringConstraints(
        min_length=1,
        max_length=255,
    ), AfterValidator(validate_database_text)]


IdempotencyKey = Annotated[str, StringConstraints(
        min_length=1,
        max_length=255,
    ), AfterValidator(validate_database_text)]


PayloadHash = Annotated[
    str,
    StringConstraints(
        pattern=r"^[a-f0-9]{64}$",
    ),
]


RecordPayload = SafeJsonObject


# ============================================================
# Validation status
# ============================================================


class ValidationStatus(str, Enum):
    """
    Supported record validation states.
    """

    PENDING = "pending"
    VALID = "valid"
    INVALID = "invalid"


# ============================================================
# Base record schema
# ============================================================


class DataRecordBase(RequestSchema):
    """
    Shared input fields for data ingestion.
    """

    external_id: ExternalID | None = None

    payload: RecordPayload

    idempotency_key: IdempotencyKey | None = None

    event_timestamp: AwareDatetime | None = None


# ============================================================
# Single record creation
# ============================================================


class DataRecordCreate(DataRecordBase):
    """
    Ingest a single record into an existing dataset.

    Dataset ownership and existence must be
    verified by the service layer.
    """

    dataset_id: uuid.UUID


# ============================================================
# Bulk record creation
# ============================================================


class DataRecordBulkCreate(RequestSchema):
    """
    Ingest multiple records into the same dataset.
    """

    dataset_id: uuid.UUID

    records: list[DataRecordBase] = Field(
        min_length=1,
        max_length=1000,
    )

    @model_validator(mode="after")
    def validate_idempotency_keys(self) -> Self:
        """
        Reject repeated explicit idempotency keys
        within the same batch.
        """

        keys = [
            record.idempotency_key
            for record in self.records
            if record.idempotency_key is not None
        ]

        if len(keys) != len(set(keys)):
            raise ValueError(
                "Duplicate idempotency keys "
                "are not allowed within a batch."
            )

        return self


# ============================================================
# Data record response
# ============================================================


class DataRecordResponse(ResponseSchema):
    """
    Serialized representation of an ingested record.
    """

    id: uuid.UUID

    dataset_id: uuid.UUID

    external_id: str | None

    payload: RecordPayload

    payload_hash: PayloadHash | None

    idempotency_key: str | None

    validation_status: ValidationStatus

    validation_errors: SafeJsonArray

    event_timestamp: AwareDatetime | None

    ingested_at: AwareDatetime

    created_at: AwareDatetime


# ============================================================
# Data record filtering
# ============================================================


class DataRecordFilter(PaginationParams, SortParams):
    """
    Record filtering, sorting and pagination.
    """

    dataset_id: uuid.UUID | None = None

    external_id: ExternalID | None = None

    validation_status: ValidationStatus | None = None

    event_from: AwareDatetime | None = None

    event_to: AwareDatetime | None = None

    ingested_from: AwareDatetime | None = None

    ingested_to: AwareDatetime | None = None

    sort_by: Literal[
        "external_id",
        "validation_status",
        "event_timestamp",
        "ingested_at",
        "created_at",
    ] = "ingested_at"

    @model_validator(mode="after")
    def validate_date_ranges(self) -> Self:

        if (
            self.event_from is not None
            and self.event_to is not None
            and self.event_from > self.event_to
        ):
            raise ValueError(
                "event_from cannot exceed event_to."
            )

        if (
            self.ingested_from is not None
            and self.ingested_to is not None
            and self.ingested_from > self.ingested_to
        ):
            raise ValueError(
                "ingested_from cannot exceed ingested_to."
            )

        return self


# ============================================================
# Paginated record response
# ============================================================


class DataRecordListResponse(
    PaginatedResponse[DataRecordResponse]
):
    """
    Paginated collection of ingested records.
    """


# ============================================================
# Bulk ingestion response
# ============================================================


class DataRecordBulkResponse(ResponseSchema):
    """
    Summary of a completed bulk ingestion operation.

    Accepted records may still have pending or
    invalid dataset validation status.
    """

    dataset_id: uuid.UUID

    total_received: int = Field(
        ge=1,
        le=1000,
    )

    accepted_count: int = Field(ge=0)

    duplicate_count: int = Field(ge=0)

    rejected_count: int = Field(ge=0)

    record_ids: list[uuid.UUID] = Field(
        default_factory=list,
    )

    errors: list[SafeJsonObject] = Field(
        default_factory=list,
    )

    @model_validator(mode="after")
    def validate_counts(self) -> Self:

        processed = (
            self.accepted_count
            + self.duplicate_count
            + self.rejected_count
        )

        if processed != self.total_received:
            raise ValueError(
                "Ingestion counts must equal "
                "total_received."
            )

        if len(self.record_ids) != self.accepted_count:
            raise ValueError(
                "Record ID count must equal "
                "accepted_count."
            )

        if len(set(self.record_ids)) != len(self.record_ids):
            raise ValueError(
                "Record IDs must be unique."
            )

        return self
