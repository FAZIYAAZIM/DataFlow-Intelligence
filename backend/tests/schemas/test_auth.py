
import uuid
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.schemas import (
    AuthenticationResponse,
    LoginRequest,
    LogoutRequest,
    PasswordChangeRequest,
    TokenPayload,
    TokenRefreshRequest,
    TokenResponse,
    TokenType,
)


# ============================================================
# Login request tests
# ============================================================


class TestLoginRequest:

    def test_valid_login(self):
        request = LoginRequest(
            email="user@example.com",
            password="ExamplePassword123",
        )

        assert request.email == "user@example.com"

        assert request.password.get_secret_value() == (
            "ExamplePassword123"
        )

    @pytest.mark.parametrize(
        "email",
        ["", "invalid", "user@", None],
    )
    def test_invalid_email(self, email):
        with pytest.raises(ValidationError):
            LoginRequest(
                email=email,
                password="ExamplePassword123",
            )

    @pytest.mark.parametrize(
        "password",
        ["", None, "A" * 129],
    )
    def test_invalid_password(self, password):
        with pytest.raises(ValidationError):
            LoginRequest(
                email="user@example.com",
                password=password,
            )

    @pytest.mark.parametrize(
        "password",
        ["A", "A" * 128],
    )
    def test_valid_login_password_boundaries(
        self, password
    ):
        request = LoginRequest(
            email="user@example.com",
            password=password,
        )

        assert request.password.get_secret_value() == (
            password
        )

    def test_password_masking(self):
        password = "ExamplePassword123"

        request = LoginRequest(
            email="user@example.com",
            password=password,
        )

        assert password not in repr(request)
        assert password not in request.model_dump_json()

    def test_extra_field_rejected(self):
        with pytest.raises(ValidationError):
            LoginRequest(
                email="user@example.com",
                password="ExamplePassword123",
                is_superuser=True,
            )


# ============================================================
# Token response tests
# ============================================================


class TestTokenResponse:

    @pytest.fixture
    def token_data(self):
        return {
            "access_token": "example-access-token",
            "refresh_token": "example-refresh-token",
            "expires_in": 900,
        }

    def test_valid_token_response(self, token_data):
        response = TokenResponse(**token_data)

        assert response.access_token == (
            "example-access-token"
        )

        assert response.refresh_token == (
            "example-refresh-token"
        )

        assert response.expires_in == 900
        assert response.token_type == "bearer"

    def test_token_json_serialization(self, token_data):
        response = TokenResponse(**token_data)

        data = response.model_dump(mode="json")

        assert data["access_token"] == (
            token_data["access_token"]
        )

        assert data["refresh_token"] == (
            token_data["refresh_token"]
        )

    def test_tokens_excluded_from_repr(self, token_data):
        response = TokenResponse(**token_data)

        assert token_data["access_token"] not in repr(
            response
        )

        assert token_data["refresh_token"] not in repr(
            response
        )

    @pytest.mark.parametrize(
        "field, value",
        [
            ("access_token", ""),
            ("refresh_token", ""),
            ("access_token", None),
            ("refresh_token", None),
            ("access_token", "A" * 8193),
            ("refresh_token", "A" * 8193),
            ("expires_in", 0),
            ("expires_in", -1),
            ("token_type", "invalid"),
        ],
    )
    def test_invalid_token_response(
        self, token_data, field, value
    ):
        token_data[field] = value

        with pytest.raises(ValidationError):
            TokenResponse(**token_data)


# ============================================================
# Refresh and logout request tests
# ============================================================


@pytest.mark.parametrize(
    "schema",
    [TokenRefreshRequest, LogoutRequest],
)
class TestRefreshTokenRequests:

    def test_valid_refresh_token(self, schema):
        request = schema(
            refresh_token="example-refresh-token"
        )

        assert request.refresh_token.get_secret_value() == (
            "example-refresh-token"
        )

    @pytest.mark.parametrize(
        "token",
        ["", None, "A" * 8193],
    )
    def test_invalid_refresh_token(self, schema, token):
        with pytest.raises(ValidationError):
            schema(refresh_token=token)

    def test_missing_refresh_token(self, schema):
        with pytest.raises(ValidationError):
            schema()

    def test_token_masking(self, schema):
        token = "example-sensitive-refresh-token"

        request = schema(refresh_token=token)

        assert token not in repr(request)
        assert token not in request.model_dump_json()

    def test_extra_fields_rejected(self, schema):
        with pytest.raises(ValidationError):
            schema(
                refresh_token="example-refresh-token",
                access_token="unexpected-token",
            )


# ============================================================
# Token payload tests
# ============================================================


class TestTokenPayload:

    @pytest.fixture
    def payload_data(self):
        return {
            "sub": uuid.uuid4(),
            "jti": uuid.uuid4(),
            "token_type": "access",
            "iat": 1800000000,
            "exp": 1800000900,
        }

    @pytest.mark.parametrize(
        "token_type",
        ["access", "refresh"],
    )
    def test_valid_token_payload(
        self, payload_data, token_type
    ):
        payload_data["token_type"] = token_type

        payload = TokenPayload(**payload_data)

        assert payload.token_type == TokenType(token_type)
        assert payload.exp > payload.iat

    @pytest.mark.parametrize(
        "field, value",
        [
            ("sub", "invalid-uuid"),
            ("jti", "invalid-uuid"),
            ("token_type", "unknown"),
            ("iat", -1),
            ("iat", True),
            ("iat", "1800000000"),
            ("exp", 0),
            ("exp", -1),
            ("exp", True),
            ("exp", "1800000900"),
        ],
    )
    def test_invalid_payload(
        self, payload_data, field, value
    ):
        payload_data[field] = value

        with pytest.raises(ValidationError):
            TokenPayload(**payload_data)

    @pytest.mark.parametrize(
        "difference",
        [0, -1, -900],
    )
    def test_invalid_token_lifetime(
        self, payload_data, difference
    ):
        payload_data["exp"] = (
            payload_data["iat"] + difference
        )

        with pytest.raises(ValidationError):
            TokenPayload(**payload_data)

    @pytest.mark.parametrize(
        "field",
        ["sub", "jti", "token_type", "iat", "exp"],
    )
    def test_missing_claim(self, payload_data, field):
        payload_data.pop(field)

        with pytest.raises(ValidationError):
            TokenPayload(**payload_data)

    def test_extra_claim_rejected(self, payload_data):
        payload_data["unexpected_claim"] = True

        with pytest.raises(ValidationError):
            TokenPayload(**payload_data)

    def test_json_serialization(self, payload_data):
        payload = TokenPayload(**payload_data)

        data = payload.model_dump(mode="json")

        assert data["sub"] == str(payload_data["sub"])
        assert data["jti"] == str(payload_data["jti"])
        assert data["token_type"] == "access"


# ============================================================
# Password change tests
# ============================================================


class TestPasswordChangeRequest:

    @pytest.fixture
    def password_data(self):
        return {
            "current_password": "OldExamplePassword123",
            "new_password": "NewExamplePassword456",
            "confirm_password": "NewExamplePassword456",
        }

    def test_valid_password_change(self, password_data):
        request = PasswordChangeRequest(**password_data)

        assert request.new_password.get_secret_value() == (
            password_data["new_password"]
        )

    def test_password_mismatch_rejected(self, password_data):
        password_data["confirm_password"] = (
            "DifferentPassword123"
        )

        with pytest.raises(ValidationError):
            PasswordChangeRequest(**password_data)

    def test_same_password_rejected(self, password_data):
        password_data["new_password"] = (
            password_data["current_password"]
        )

        password_data["confirm_password"] = (
            password_data["current_password"]
        )

        with pytest.raises(ValidationError):
            PasswordChangeRequest(**password_data)

    @pytest.mark.parametrize(
        "field, value",
        [
            ("current_password", ""),
            ("current_password", None),
            ("current_password", "A" * 129),
            ("new_password", ""),
            ("new_password", "A" * 11),
            ("new_password", "A" * 129),
            ("confirm_password", ""),
            ("confirm_password", "A" * 11),
            ("confirm_password", "A" * 129),
        ],
    )
    def test_invalid_password_fields(
        self, password_data, field, value
    ):
        password_data[field] = value

        with pytest.raises(ValidationError):
            PasswordChangeRequest(**password_data)

    @pytest.mark.parametrize(
        "field",
        [
            "current_password",
            "new_password",
            "confirm_password",
        ],
    )
    def test_missing_password_field(
        self, password_data, field
    ):
        password_data.pop(field)

        with pytest.raises(ValidationError):
            PasswordChangeRequest(**password_data)

    def test_passwords_masked(self, password_data):
        request = PasswordChangeRequest(**password_data)

        for password in password_data.values():
            assert password not in repr(request)
            assert password not in request.model_dump_json()


# ============================================================
# Authentication response tests
# ============================================================


class TestAuthenticationResponse:

    @pytest.fixture
    def authentication_data(self):
        now = datetime.now(timezone.utc)

        return {
            "access_token": "example-access-token",
            "refresh_token": "example-refresh-token",
            "expires_in": 900,
            "user": {
                "id": uuid.uuid4(),
                "full_name": "Test User",
                "email": "user@example.com",
                "is_active": True,
                "is_superuser": False,
                "created_at": now,
                "updated_at": now,
            },
        }

    def test_valid_authentication_response(
        self, authentication_data
    ):
        response = AuthenticationResponse(
            **authentication_data
        )

        assert response.user.full_name == "Test User"
        assert response.user.is_active is True
        assert response.token_type == "bearer"

    def test_nested_user_serialization(
        self, authentication_data
    ):
        response = AuthenticationResponse(
            **authentication_data
        )

        data = response.model_dump(mode="json")

        assert data["user"]["email"] == "user@example.com"

    def test_missing_user_rejected(
        self, authentication_data
    ):
        authentication_data.pop("user")

        with pytest.raises(ValidationError):
            AuthenticationResponse(**authentication_data)

    def test_invalid_nested_user(
        self, authentication_data
    ):
        authentication_data["user"]["email"] = "invalid"

        with pytest.raises(ValidationError):
            AuthenticationResponse(**authentication_data)

    def test_password_hash_excluded(
        self, authentication_data
    ):
        authentication_data["user"]["hashed_password"] = (
            "example-sensitive-hash"
        )

        response = AuthenticationResponse(
            **authentication_data
        )

        assert "hashed_password" not in (
            response.model_dump()["user"]
        )

        assert "example-sensitive-hash" not in (
            response.model_dump_json()
        )
