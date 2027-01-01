
import uuid
from enum import Enum
from typing import Annotated, Literal, Self

from pydantic import (
    Field,
    StrictBool,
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
# Reusable data source validation types
# ============================================================


DataSourceName = Annotated[str, StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=150,
    ), AfterValidator(validate_database_text)]


DataSourceDescription = Annotated[str, StringConstraints(
        strip_whitespace=True,
        max_length=5000,
    ), AfterValidator(validate_database_text)]


DataSourceConfiguration = SafeJsonObject


# ============================================================
# Supported data source types
# ============================================================


class DataSourceType(str, Enum):
    """
    Supported external data source categories.
    """

    REST_API = "rest_api"
    DATABASE = "database"
    CSV = "csv"
    JSON = "json"
    WEBHOOK = "webhook"
    STREAM = "stream"
    MANUAL = "manual"


# ============================================================
# Base data source schema
# ============================================================


class DataSourceBase(RequestSchema):
    """
    Shared input fields for data source registration.
    """

    name: DataSourceName

    description: DataSourceDescription | None = None

    source_type: DataSourceType

    is_active: StrictBool = True


# ============================================================
# Data source creation
# ============================================================


class DataSourceCreate(DataSourceBase):
    """
    Request schema for registering a new data source.

    Ownership is assigned by the service layer.
    Configuration may contain sensitive information.
    """

    configuration: DataSourceConfiguration = Field(
        default_factory=dict,
        repr=False,
        description="Connector-specific configuration.",
    )


# ============================================================
# Data source update
# ============================================================


class DataSourceUpdate(RequestSchema):
    """
    Partial update schema for an existing data source.

    Source type and ownership cannot be modified
    through this schema.
    """

    name: DataSourceName | None = None

    description: DataSourceDescription | None = None

    configuration: DataSourceConfiguration | None = Field(
        default=None,
        repr=False,
    )

    is_active: StrictBool | None = None

    @model_validator(mode="after")
    def validate_update(self) -> Self:
        """
        Reject empty updates and null values for
        non-nullable database fields.
        """

        if not self.model_fields_set:
            raise ValueError(
                "At least one field must be provided."
            )

        non_nullable_fields = (
            "name",
            "configuration",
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
# Data source response
# ============================================================


class DataSourceResponse(TimestampSchema):
    """
    Safe representation of a registered data source.

    Raw connector configuration is intentionally
    excluded to avoid exposing credentials.
    """

    id: uuid.UUID

    user_id: uuid.UUID

    name: DataSourceName

    description: str | None

    source_type: DataSourceType

    is_active: bool


# ============================================================
# Data source filtering and sorting
# ============================================================


class DataSourceFilter(PaginationParams, SortParams):
    """
    Filtering, sorting and pagination parameters
    for data source collections.
    """

    search: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=150,
        ),
        AfterValidator(validate_database_text),
    ] | None = None

    source_type: DataSourceType | None = None

    is_active: bool | None = None

    sort_by: Literal[
        "name",
        "source_type",
        "is_active",
        "created_at",
        "updated_at",
    ] = "created_at"


# ============================================================
# Paginated data source response
# ============================================================


class DataSourceListResponse(
    PaginatedResponse[DataSourceResponse]
):
    """
    Paginated collection of safe data source responses.
    """
