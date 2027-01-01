
import uuid
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    Field,
    StrictBool,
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


DatasetName = Annotated[str, StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=150,
    ), AfterValidator(validate_database_text)]

DatasetDescription = Annotated[str, StringConstraints(
        strip_whitespace=True,
        max_length=5000,
    ), AfterValidator(validate_database_text)]

DatasetSchemaDefinition = SafeJsonObject

DatasetMetadata = SafeJsonObject


# ============================================================
# Base dataset schema
# ============================================================


class DatasetBase(RequestSchema):
    """
    Shared dataset registration fields.
    """

    name: DatasetName

    description: DatasetDescription | None = None

    schema_definition: DatasetSchemaDefinition = Field(
        default_factory=dict,
    )

    metadata_info: DatasetMetadata = Field(
        default_factory=dict,
    )

    is_active: StrictBool = True


# ============================================================
# Dataset creation
# ============================================================


class DatasetCreate(DatasetBase):
    """
    Register a dataset under an existing data source.

    Data source ownership must be verified by
    the service layer.
    """

    data_source_id: uuid.UUID


# ============================================================
# Dataset update
# ============================================================


class DatasetUpdate(RequestSchema):
    """
    Partial update of an existing dataset.

    Ownership and ingestion statistics cannot
    be modified through this schema.
    """

    name: DatasetName | None = None

    description: DatasetDescription | None = None

    schema_definition: DatasetSchemaDefinition | None = None

    metadata_info: DatasetMetadata | None = None

    is_active: StrictBool | None = None

    @model_validator(mode="after")
    def validate_update(self) -> Self:

        if not self.model_fields_set:
            raise ValueError(
                "At least one field must be provided."
            )

        non_nullable_fields = (
            "name",
            "schema_definition",
            "metadata_info",
            "is_active",
        )

        for field_name in non_nullable_fields:
            if (
                field_name in self.model_fields_set
                and getattr(self, field_name) is None
            ):
                raise ValueError(
                    f"{field_name} cannot be null."
                )

        return self


# ============================================================
# Dataset response
# ============================================================


class DatasetResponse(TimestampSchema):
    """
    Serialized dataset information.
    """

    id: uuid.UUID

    data_source_id: uuid.UUID

    name: str

    description: str | None

    schema_definition: DatasetSchemaDefinition

    metadata_info: DatasetMetadata

    record_count: int = Field(ge=0, le=MAX_BIGINT)

    is_active: bool

    last_ingested_at: AwareDatetime | None


# ============================================================
# Dataset filtering
# ============================================================


class DatasetFilter(PaginationParams, SortParams):
    """
    Dataset search, filtering, sorting and pagination.
    """

    data_source_id: uuid.UUID | None = None

    search: DatasetName | None = None

    is_active: bool | None = None

    min_record_count: int | None = Field(
        default=None,
        ge=0,
        le=MAX_BIGINT,
    )

    max_record_count: int | None = Field(
        default=None,
        ge=0,
        le=MAX_BIGINT,
    )

    sort_by: Literal[
        "name",
        "record_count",
        "is_active",
        "last_ingested_at",
        "created_at",
        "updated_at",
    ] = "created_at"

    @model_validator(mode="after")
    def validate_record_count_range(self) -> Self:

        if (
            self.min_record_count is not None
            and self.max_record_count is not None
            and self.min_record_count > self.max_record_count
        ):
            raise ValueError(
                "Minimum record count cannot exceed "
                "maximum record count."
            )

        return self


# ============================================================
# Paginated dataset response
# ============================================================


class DatasetListResponse(
    PaginatedResponse[DatasetResponse]
):
    """
    Paginated collection of datasets.
    """
