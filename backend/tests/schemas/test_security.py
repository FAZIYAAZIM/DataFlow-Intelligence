
import pytest

from pydantic import ValidationError

from app.schemas import (
    BaseSchema,
    RequestSchema,
    ResponseSchema,
    LoginRequest,
    UserCreate,
    TokenRefreshRequest,
    PasswordChangeRequest,
)


# ============================================================
# Base schema security configuration
# ============================================================


class TestSchemaSecurityConfiguration:

    @pytest.mark.parametrize(
        "schema",
        [
            BaseSchema,
            RequestSchema,
            ResponseSchema,
            LoginRequest,
            UserCreate,
            TokenRefreshRequest,
            PasswordChangeRequest,
        ],
    )
    def test_sensitive_input_hidden_in_errors(
        self, schema
    ):
        assert (
            schema.model_config.get(
                "hide_input_in_errors"
            )
            is True
        )

    def test_request_schema_forbids_extra_fields(self):
        assert (
            RequestSchema.model_config.get("extra")
            == "forbid"
        )

    def test_response_schema_supports_orm(self):
        assert (
            ResponseSchema.model_config.get(
                "from_attributes"
            )
            is True
        )


# ============================================================
# Sensitive authentication validation errors
# ============================================================


class TestSensitiveValidationErrors:

    @pytest.mark.parametrize(
        "representation",
        [str, repr],
    )
    def test_invalid_password_not_exposed(
        self, representation
    ):
        secret = "TEST_PRIVATE_PASSWORD_" + "x" * 150

        with pytest.raises(ValidationError) as exc:
            LoginRequest(
                email="test@example.com",
                password=secret,
            )

        assert secret not in representation(exc.value)
        assert "TEST_PRIVATE_PASSWORD_" not in (
            representation(exc.value)
        )

    @pytest.mark.parametrize(
        "representation",
        [str, repr],
    )
    def test_invalid_refresh_token_not_exposed(
        self, representation
    ):
        secret = "TEST_PRIVATE_TOKEN_" + "x" * 8200

        with pytest.raises(ValidationError) as exc:
            TokenRefreshRequest(
                refresh_token=secret,
            )

        assert secret not in representation(exc.value)
        assert "TEST_PRIVATE_TOKEN_" not in (
            representation(exc.value)
        )

    @pytest.mark.parametrize(
        "representation",
        [str, repr],
    )
    def test_registration_password_not_exposed(
        self, representation
    ):
        secret = "Private123"

        with pytest.raises(ValidationError) as exc:
            UserCreate(
                full_name="Test User",
                email="test@example.com",
                password=secret,
            )

        assert secret not in representation(exc.value)

    @pytest.mark.parametrize(
        "representation",
        [str, repr],
    )
    def test_password_mismatch_does_not_expose_secrets(
        self, representation
    ):
        current = "CurrentPrivatePassword123"
        new = "NewPrivatePassword456"
        confirmation = "DifferentPrivatePassword789"

        with pytest.raises(ValidationError) as exc:
            PasswordChangeRequest(
                current_password=current,
                new_password=new,
                confirm_password=confirmation,
            )

        error_text = representation(exc.value)

        assert current not in error_text
        assert new not in error_text
        assert confirmation not in error_text

    def test_structured_errors_without_input(self):
        secret = "TEST_PRIVATE_PASSWORD_" + "x" * 150

        with pytest.raises(ValidationError) as exc:
            LoginRequest(
                email="test@example.com",
                password=secret,
            )

        errors = exc.value.errors(
            include_input=False,
            include_context=False,
        )

        assert secret not in str(errors)

        for error in errors:
            assert "input" not in error
            assert "ctx" not in error
