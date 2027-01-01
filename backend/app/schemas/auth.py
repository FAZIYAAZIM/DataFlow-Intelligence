
import uuid
from enum import Enum
from typing import Annotated, Literal, Self

from pydantic import (
    Field,
    SecretStr,
    StrictInt,
    StringConstraints,
    model_validator,
)

from app.schemas.common import (
    RequestSchema,
    ResponseSchema,
)

from app.schemas.user import (
    UserEmail,
    UserPassword,
    UserResponse,
)


# ============================================================
# Reusable authentication types
# ============================================================


LoginPassword = Annotated[
    SecretStr,
    Field(
        min_length=1,
        max_length=128,
    ),
]


SecretToken = Annotated[
    SecretStr,
    Field(
        min_length=1,
        max_length=8192,
    ),
]


PublicToken = Annotated[
    str,
    StringConstraints(
        min_length=1,
        max_length=8192,
    ),
]


# ============================================================
# Token types
# ============================================================


class TokenType(str, Enum):
    """
    Supported authentication token categories.
    """

    ACCESS = "access"
    REFRESH = "refresh"


# ============================================================
# Login request
# ============================================================


class LoginRequest(RequestSchema):
    """
    Credentials submitted during authentication.
    """

    email: UserEmail

    password: LoginPassword


# ============================================================
# Token response
# ============================================================


class TokenResponse(ResponseSchema):
    """
    Authentication tokens returned to the client.
    """

    access_token: PublicToken = Field(
        repr=False,
    )

    refresh_token: PublicToken = Field(
        repr=False,
    )

    token_type: Literal["bearer"] = "bearer"

    expires_in: int = Field(
        gt=0,
        description="Access token lifetime in seconds.",
    )


# ============================================================
# Token refresh request
# ============================================================


class TokenRefreshRequest(RequestSchema):
    """
    Request to renew authentication tokens.
    """

    refresh_token: SecretToken


# ============================================================
# JWT payload
# ============================================================


class TokenPayload(RequestSchema):
    """
    Expected structure of decoded JWT claims.

    Cryptographic signature verification must be
    performed separately by the token service.
    """

    sub: uuid.UUID

    jti: uuid.UUID

    token_type: TokenType

    iat: StrictInt = Field(
        ge=0,
    )

    exp: StrictInt = Field(
        gt=0,
    )

    @model_validator(mode="after")
    def validate_token_lifetime(self) -> Self:
        """
        Ensure expiration follows issuance.
        """

        if self.exp <= self.iat:
            raise ValueError(
                "Token expiration must be after issuance."
            )

        return self


# ============================================================
# Password change request
# ============================================================


class PasswordChangeRequest(RequestSchema):
    """
    Request to change an existing account password.
    """

    current_password: LoginPassword

    new_password: UserPassword

    confirm_password: UserPassword

    @model_validator(mode="after")
    def validate_password_change(self) -> Self:
        """
        Ensure passwords match and the new password
        differs from the current password.
        """

        current = self.current_password.get_secret_value()

        new = self.new_password.get_secret_value()

        confirmation = self.confirm_password.get_secret_value()

        if new != confirmation:
            raise ValueError(
                "New password and confirmation do not match."
            )

        if current == new:
            raise ValueError(
                "New password must differ from current password."
            )

        return self


# ============================================================
# Logout request
# ============================================================


class LogoutRequest(RequestSchema):
    """
    Request to revoke a refresh token.
    """

    refresh_token: SecretToken


# ============================================================
# Authentication response
# ============================================================


class AuthenticationResponse(TokenResponse):
    """
    Successful authentication response containing
    tokens and safe user account information.
    """

    user: UserResponse
