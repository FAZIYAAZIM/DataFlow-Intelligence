
import uuid
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    EmailStr,
    Field,
    SecretStr,
    StrictBool,
    StringConstraints,
    model_validator,
)

from app.schemas.text_types import validate_database_text

from app.schemas.common import (
    RequestSchema,
    ResponseSchema,
    TimestampSchema,
)


# ============================================================
# Reusable user-specific validation types
# ============================================================


FullName = Annotated[str, StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=150,
    ), AfterValidator(validate_database_text)]


def validate_email_length(value: str) -> str:
    """
    Ensure the normalized email fits the database column.
    """

    if len(value) > 255:
        raise ValueError(
            "Email address must not exceed 255 characters."
        )

    return value


UserEmail = Annotated[
    EmailStr,
    AfterValidator(validate_email_length),
]


UserPassword = Annotated[
    SecretStr,
    Field(
        min_length=12,
        max_length=128,
    ),
]


# ============================================================
# Base user schema
# ============================================================


class UserBase(RequestSchema):
    """
    Shared validation rules for user account information.
    """

    full_name: FullName

    email: UserEmail


# ============================================================
# User registration
# ============================================================


class UserCreate(UserBase):
    """
    Request schema for creating a new user account.

    Account privileges and password hashing are managed
    by the service layer.
    """

    password: UserPassword


# ============================================================
# User profile update
# ============================================================


class UserUpdate(RequestSchema):
    """
    Partial update schema for ordinary user profiles.
    """

    full_name: FullName | None = None

    email: UserEmail | None = None

    @model_validator(mode="after")
    def validate_update(self) -> Self:
        """
        Reject empty updates and explicit null values.
        """

        if not self.model_fields_set:
            raise ValueError(
                "At least one field must be provided."
            )

        for field_name in self.model_fields_set:
            if getattr(self, field_name) is None:
                raise ValueError(
                    f"{field_name} cannot be null."
                )

        return self


# ============================================================
# User response
# ============================================================


class UserResponse(TimestampSchema):
    """
    Safe representation of a user account.

    Passwords and password hashes are intentionally
    excluded from this schema.
    """

    id: uuid.UUID

    full_name: FullName

    email: UserEmail

    is_active: bool

    is_superuser: bool


# ============================================================
# Administrative user update
# ============================================================


class UserAdminUpdate(RequestSchema):
    """
    Administrative account management schema.

    Access must be restricted to authorized administrators
    by the future authentication and authorization layer.
    """

    is_active: StrictBool | None = None

    is_superuser: StrictBool | None = None

    @model_validator(mode="after")
    def validate_update(self) -> Self:
        """
        Reject empty updates and explicit null values.
        """

        if not self.model_fields_set:
            raise ValueError(
                "At least one administrative field "
                "must be provided."
            )

        for field_name in self.model_fields_set:
            if getattr(self, field_name) is None:
                raise ValueError(
                    f"{field_name} cannot be null."
                )

        return self
