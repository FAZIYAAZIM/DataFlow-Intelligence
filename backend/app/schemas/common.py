from app.schemas.limits import MAX_INTEGER, MAX_BIGINT
from datetime import datetime
from enum import Enum
from typing import Annotated, Generic, TypeVar
from pydantic import BeforeValidator
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
)


# ============================================================
# Reusable types
# ============================================================


T = TypeVar("T")


NonEmptyString = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
    ),
]


# ============================================================
# Base schemas
# ============================================================


class BaseSchema(BaseModel):
    """
    Common configuration shared by application schemas.
    """

    model_config = ConfigDict(
        validate_default=True,
        hide_input_in_errors=True,
    )

class RequestSchema(BaseSchema):
    """
    Base schema for incoming API requests.

    Rejects unexpected fields to prevent accidental
    or unauthorized field submission.
    """

    model_config = ConfigDict(
        extra="forbid",
    )


class ResponseSchema(BaseSchema):
    """
    Base schema for outgoing API responses.

    Supports serialization from SQLAlchemy ORM objects.
    """

    model_config = ConfigDict(
        from_attributes=True,
    )


# ============================================================
# Timestamp schema
# ============================================================


class TimestampSchema(ResponseSchema):
    """
    Standard timezone-aware database timestamps.
    """

    created_at: AwareDatetime
    updated_at: AwareDatetime


# ============================================================
# Pagination
# ============================================================
def validate_pagination_integer(value: object) -> int:
    """Accept integers and decimal integer strings."""

    if type(value) is int:
        return value

    if isinstance(value, str):
        if value.isascii() and value.isdecimal():
            return int(value)

    raise ValueError(
        "Pagination values must be integers."
    )


PaginationInteger = Annotated[
    int,
    BeforeValidator(validate_pagination_integer),
]

class PaginationParams(RequestSchema):

    limit: PaginationInteger = Field(
        default=20,
        ge=1,
        le=100,
    )

    offset: PaginationInteger = Field(
        default=0,
        ge=0,
        le=MAX_INTEGER,
    )


class PaginationMeta(ResponseSchema):

    total: PaginationInteger = Field(
        ge=0,
        le=MAX_BIGINT,
    )

    limit: PaginationInteger = Field(
        ge=1,
        le=100,
    )

    offset: PaginationInteger = Field(
        ge=0,
        le=MAX_INTEGER,
    )

    @computed_field
    @property
    def total_pages(self) -> int:
        return (
            self.total + self.limit - 1
        ) // self.limit

    @computed_field
    @property
    def has_next(self) -> bool:
        return (
            self.offset + self.limit
        ) < self.total

    @computed_field
    @property
    def has_previous(self) -> bool:
        return self.offset > 0 and self.total > 0


class PaginatedResponse(ResponseSchema, Generic[T]):
    """
    Generic paginated response for any resource type.
    """

    items: list[T]

    pagination: PaginationMeta


# ============================================================
# Sorting
# ============================================================


class SortOrder(str, Enum):
    """
    Supported sorting directions.
    """

    ASC = "asc"
    DESC = "desc"


class SortParams(RequestSchema):
    """
    Common sorting parameters.

    Resource-specific schemas must restrict sort_by
    to supported fields.
    """

    sort_by: NonEmptyString = Field(
        default="created_at",
        max_length=100,
    )

    sort_order: SortOrder = SortOrder.DESC


# ============================================================
# Standard message response
# ============================================================


class MessageResponse(ResponseSchema):
    """
    Standard response for successful operations.
    """

    message: NonEmptyString
