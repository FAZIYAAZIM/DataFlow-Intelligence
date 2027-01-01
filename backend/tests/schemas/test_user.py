
import uuid
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.models import User
from app.schemas import (
    UserCreate,
    UserUpdate,
    UserResponse,
    UserAdminUpdate,
)


# ============================================================
# Shared test fixtures
# ============================================================


@pytest.fixture
def valid_user_data():
    return {
        "full_name": "Test User",
        "email": "user@example.com",
        "password": "ExamplePassword123!",
    }


# ============================================================
# User registration tests
# ============================================================


class TestUserCreate:

    def test_valid_registration(self, valid_user_data):
        user = UserCreate(**valid_user_data)

        assert user.full_name == "Test User"
        assert user.email == "user@example.com"

        assert user.password.get_secret_value() == (
            valid_user_data["password"]
        )

    def test_name_whitespace_removed(self, valid_user_data):
        valid_user_data["full_name"] = "  Test User  "

        user = UserCreate(**valid_user_data)

        assert user.full_name == "Test User"

    @pytest.mark.parametrize(
        "name",
        ["", " ", "   ", None, "A" * 151],
    )
    def test_invalid_name(self, valid_user_data, name):
        valid_user_data["full_name"] = name

        with pytest.raises(ValidationError):
            UserCreate(**valid_user_data)

    @pytest.mark.parametrize(
        "email",
        [
            "",
            "invalid",
            "user@",
            "@example.com",
            "user example@example.com",
            None,
        ],
    )
    def test_invalid_email(self, valid_user_data, email):
        valid_user_data["email"] = email

        with pytest.raises(ValidationError):
            UserCreate(**valid_user_data)

    @pytest.mark.parametrize(
        "length",
        [12, 16, 64, 128],
    )
    def test_valid_password_lengths(
        self, valid_user_data, length
    ):
        valid_user_data["password"] = "A" * length

        user = UserCreate(**valid_user_data)

        assert len(
            user.password.get_secret_value()
        ) == length

    @pytest.mark.parametrize(
        "password",
        ["", "A", "A" * 11, "A" * 129, None],
    )
    def test_invalid_password(
        self, valid_user_data, password
    ):
        valid_user_data["password"] = password

        with pytest.raises(ValidationError):
            UserCreate(**valid_user_data)

    def test_password_whitespace_preserved(
        self, valid_user_data
    ):
        password = "  ExamplePassword123  "

        valid_user_data["password"] = password

        user = UserCreate(**valid_user_data)

        assert user.password.get_secret_value() == password

    @pytest.mark.parametrize(
        "field",
        [
            "full_name",
            "email",
            "password",
        ],
    )
    def test_missing_required_field(
        self, valid_user_data, field
    ):
        valid_user_data.pop(field)

        with pytest.raises(ValidationError):
            UserCreate(**valid_user_data)

    @pytest.mark.parametrize(
        "field, value",
        [
            ("id", uuid.uuid4()),
            ("is_superuser", True),
            ("is_active", True),
            ("hashed_password", "example-hash"),
            ("created_at", "2027-01-01T00:00:00Z"),
        ],
    )
    def test_protected_registration_fields(
        self, valid_user_data, field, value
    ):
        valid_user_data[field] = value

        with pytest.raises(ValidationError):
            UserCreate(**valid_user_data)

    def test_password_masked_in_repr(
        self, valid_user_data
    ):
        user = UserCreate(**valid_user_data)

        assert valid_user_data["password"] not in repr(user)

    def test_password_masked_in_json(
        self, valid_user_data
    ):
        user = UserCreate(**valid_user_data)

        assert valid_user_data["password"] not in (
            user.model_dump_json()
        )


# ============================================================
# User profile update tests
# ============================================================


class TestUserUpdate:

    def test_update_name(self):
        update = UserUpdate(full_name="Updated User")

        assert update.full_name == "Updated User"

        assert update.model_dump(exclude_unset=True) == {
            "full_name": "Updated User"
        }

    def test_update_email(self):
        update = UserUpdate(email="updated@example.com")

        assert update.email == "updated@example.com"

    def test_update_multiple_fields(self):
        update = UserUpdate(
            full_name="Updated User",
            email="updated@example.com",
        )

        assert len(
            update.model_dump(exclude_unset=True)
        ) == 2

    def test_empty_update_rejected(self):
        with pytest.raises(ValidationError):
            UserUpdate()

    @pytest.mark.parametrize(
        "data",
        [
            {"full_name": None},
            {"email": None},
            {"full_name": ""},
            {"full_name": "   "},
            {"email": "invalid"},
            {"password": "ExamplePassword123"},
            {"is_superuser": True},
            {"is_active": False},
            {"hashed_password": "example-hash"},
        ],
    )
    def test_invalid_update(self, data):
        with pytest.raises(ValidationError):
            UserUpdate(**data)


# ============================================================
# Administrative update tests
# ============================================================


class TestUserAdminUpdate:

    @pytest.mark.parametrize(
        "value",
        [True, False],
    )
    def test_active_status_update(self, value):
        update = UserAdminUpdate(is_active=value)

        assert update.is_active is value

    @pytest.mark.parametrize(
        "value",
        [True, False],
    )
    def test_superuser_status_update(self, value):
        update = UserAdminUpdate(is_superuser=value)

        assert update.is_superuser is value

    def test_multiple_admin_fields(self):
        update = UserAdminUpdate(
            is_active=True,
            is_superuser=False,
        )

        assert update.model_dump(exclude_unset=True) == {
            "is_active": True,
            "is_superuser": False,
        }

    @pytest.mark.parametrize(
        "data",
        [
            {},
            {"is_active": None},
            {"is_superuser": None},
            {"is_active": "true"},
            {"is_active": "false"},
            {"is_active": 1},
            {"is_active": 0},
            {"is_superuser": "true"},
            {"is_superuser": 1},
            {"email": "user@example.com"},
            {"full_name": "Unauthorized"},
        ],
    )
    def test_invalid_admin_update(self, data):
        with pytest.raises(ValidationError):
            UserAdminUpdate(**data)


# ============================================================
# User response and ORM serialization tests
# ============================================================


class TestUserResponse:

    @pytest.fixture
    def orm_user(self):
        now = datetime.now(timezone.utc)

        return User(
            id=uuid.uuid4(),
            full_name="Test User",
            email="user@example.com",
            hashed_password="example-sensitive-hash",
            is_active=True,
            is_superuser=False,
            created_at=now,
            updated_at=now,
        )

    def test_orm_serialization(self, orm_user):
        response = UserResponse.model_validate(orm_user)

        assert response.id == orm_user.id
        assert response.full_name == orm_user.full_name
        assert response.email == orm_user.email

    def test_password_hash_excluded(self, orm_user):
        response = UserResponse.model_validate(orm_user)

        data = response.model_dump()

        assert "hashed_password" not in data
        assert "password" not in data

    def test_sensitive_value_excluded(self, orm_user):
        response = UserResponse.model_validate(orm_user)

        assert orm_user.hashed_password not in (
            response.model_dump_json()
        )

    def test_response_fields(self, orm_user):
        response = UserResponse.model_validate(orm_user)

        assert set(response.model_dump()) == {
            "id",
            "full_name",
            "email",
            "is_active",
            "is_superuser",
            "created_at",
            "updated_at",
        }

    def test_timezone_aware_response(self, orm_user):
        response = UserResponse.model_validate(orm_user)

        assert response.created_at.utcoffset() is not None
        assert response.updated_at.utcoffset() is not None
