
"""PostgreSQL integration tests for BaseRepository."""

from uuid import uuid4

import pytest

from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError

from app.models.user import User
from app.models.data_source import DataSource
from app.repositories import BaseRepository


# ============================================================
# Test repository
# ============================================================


class SampleUserRepository(BaseRepository[User]):

    updatable_fields = frozenset({
        "full_name",
        "email",
    })

    def __init__(self, session):
        super().__init__(session, User)


# ============================================================
# Fixtures
# ============================================================


@pytest.fixture
def repository(db_session):
    return SampleUserRepository(db_session)


@pytest.fixture
def user_data():
    return {
        "full_name": "Repository Test User",
        "email": f"{uuid4().hex}@example.com",
        "hashed_password": "test-password-hash",
    }


@pytest.fixture
def user(repository, user_data):
    return repository.create(user_data)


# ============================================================
# Create operations
# ============================================================


class TestRepositoryCreate:

    def test_create_user(
        self, repository, user_data
    ):
        user = repository.create(user_data)

        assert isinstance(user, User)
        assert user.id is not None
        assert user.full_name == user_data["full_name"]
        assert user.email == user_data["email"]

    def test_create_populates_defaults(
        self, repository, user_data
    ):
        user = repository.create(user_data)

        assert user.is_active is True
        assert user.is_superuser is False
        assert user.created_at is not None
        assert user.updated_at is not None

    def test_create_persistent_instance(
        self, repository, user_data
    ):
        user = repository.create(user_data)

        state = inspect(user)

        assert state.persistent
        assert state.session is repository.session

    def test_create_record_visible_in_database(
        self, repository, user_data
    ):
        user = repository.create(user_data)

        result = repository.session.scalar(
            select(User).where(User.id == user.id)
        )

        assert result is not None
        assert result.id == user.id

    @pytest.mark.parametrize(
        "field",
        [
            "unknown_field",
            "password",
            "invalid_attribute",
            "__dict__",
        ],
    )
    def test_create_rejects_unknown_fields(
        self, repository, user_data, field
    ):
        user_data[field] = "invalid"

        with pytest.raises(
            ValueError,
            match="Unknown model fields",
        ):
            repository.create(user_data)

    def test_create_duplicate_email(
        self, repository, user_data
    ):
        repository.create(user_data)

        with pytest.raises(IntegrityError):
            with repository.session.begin_nested():
                repository.create(user_data)

    def test_create_does_not_modify_input(
        self, repository, user_data
    ):
        original = user_data.copy()

        repository.create(user_data)

        assert user_data == original


# ============================================================
# Retrieve operations
# ============================================================


class TestRepositoryRetrieve:

    def test_get_existing_user(
        self, repository, user
    ):
        result = repository.get_by_id(user.id)

        assert result is not None
        assert result.id == user.id

    def test_get_nonexistent_user(
        self, repository
    ):
        assert repository.get_by_id(uuid4()) is None

    def test_get_returns_same_session_instance(
        self, repository, user
    ):
        result = repository.get_by_id(user.id)

        assert result is user

    def test_get_deleted_user(
        self, repository, user
    ):
        user_id = user.id

        repository.delete(user)

        assert repository.get_by_id(user_id) is None


# ============================================================
# Collection retrieval and pagination
# ============================================================


class TestRepositoryGetAll:

    def test_get_all_returns_list(
        self, repository
    ):
        result = repository.get_all()

        assert isinstance(result, list)

    def test_get_all_respects_limit(
        self, repository, user_data
    ):
        for _ in range(5):
            repository.create({
                **user_data,
                "email": f"{uuid4().hex}@example.com",
            })

        result = repository.get_all(limit=3)

        assert len(result) == 3

    def test_get_all_deterministic_order(
        self, repository, user_data
    ):
        for _ in range(5):
            repository.create({
                **user_data,
                "email": f"{uuid4().hex}@example.com",
            })

        result = repository.get_all(limit=100)

        ids = [item.id for item in result]

        assert ids == sorted(ids)

    def test_get_all_offset(
        self, repository, user_data
    ):
        for _ in range(5):
            repository.create({
                **user_data,
                "email": f"{uuid4().hex}@example.com",
            })

        first_page = repository.get_all(
            limit=2,
            offset=0,
        )

        second_page = repository.get_all(
            limit=2,
            offset=2,
        )

        first_ids = {
            item.id for item in first_page
        }

        second_ids = {
            item.id for item in second_page
        }

        assert len(first_page) == 2
        assert len(second_page) == 2
        assert first_ids.isdisjoint(second_ids)

    def test_get_all_offset_beyond_count(
        self, repository
    ):
        result = repository.get_all(
            offset=repository.count() + 1,
        )

        assert result == []

    @pytest.mark.parametrize(
        "limit",
        [
            0,
            -1,
            101,
            1000,
            True,
            False,
            10.0,
            10.5,
            "10",
            None,
        ],
    )
    def test_invalid_limit(
        self, repository, limit
    ):
        with pytest.raises(ValueError, match="limit"):
            repository.get_all(limit=limit)

    @pytest.mark.parametrize(
        "offset",
        [
            -1,
            2_147_483_648,
            True,
            False,
            1.0,
            1.5,
            "10",
            None,
        ],
    )
    def test_invalid_offset(
        self, repository, offset
    ):
        with pytest.raises(ValueError, match="offset"):
            repository.get_all(offset=offset)

    @pytest.mark.parametrize(
        "limit",
        [1, 20, 100],
    )
    def test_valid_limit_boundaries(
        self, repository, limit
    ):
        result = repository.get_all(limit=limit)

        assert len(result) <= limit


# ============================================================
# Update operations
# ============================================================


class TestRepositoryUpdate:

    def test_update_full_name(
        self, repository, user
    ):
        result = repository.update(
            user,
            {"full_name": "Updated Name"},
        )

        assert result.full_name == "Updated Name"
        assert result is user

    def test_update_email(
        self, repository, user
    ):
        email = f"{uuid4().hex}@example.com"

        result = repository.update(
            user,
            {"email": email},
        )

        assert result.email == email

    def test_update_multiple_fields(
        self, repository, user
    ):
        email = f"{uuid4().hex}@example.com"

        result = repository.update(
            user,
            {
                "full_name": "New Name",
                "email": email,
            },
        )

        assert result.full_name == "New Name"
        assert result.email == email

    def test_update_persisted_in_database(
        self, repository, user
    ):
        repository.update(
            user,
            {"full_name": "Persisted Name"},
        )

        repository.session.expire(user)

        assert user.full_name == "Persisted Name"

    def test_empty_update_rejected(
        self, repository, user
    ):
        with pytest.raises(
            ValueError,
            match="cannot be empty",
        ):
            repository.update(user, {})

    @pytest.mark.parametrize(
        "field",
        [
            "id",
            "hashed_password",
            "is_active",
            "is_superuser",
            "created_at",
            "updated_at",
            "unknown_field",
            "__dict__",
        ],
    )
    def test_prohibited_update_fields(
        self, repository, user, field
    ):
        with pytest.raises(
            ValueError,
            match="Fields cannot be updated",
        ):
            repository.update(
                user,
                {field: "invalid"},
            )

    def test_mixed_update_rejected_atomically(
        self, repository, user
    ):
        original_name = user.full_name

        with pytest.raises(ValueError):
            repository.update(
                user,
                {
                    "full_name": "Unauthorized Change",
                    "is_superuser": True,
                },
            )

        assert user.full_name == original_name
        assert user.is_superuser is False

    def test_base_repository_denies_updates(
        self, db_session, user
    ):
        repository = BaseRepository(
            db_session,
            User,
        )

        with pytest.raises(
            ValueError,
            match="Fields cannot be updated",
        ):
            repository.update(
                user,
                {"full_name": "Denied"},
            )


# ============================================================
# Delete operations
# ============================================================


class TestRepositoryDelete:

    def test_delete_existing_user(
        self, repository, user
    ):
        user_id = user.id

        repository.delete(user)

        assert repository.get_by_id(user_id) is None

    def test_delete_returns_none(
        self, repository, user
    ):
        result = repository.delete(user)

        assert result is None

    def test_delete_changes_instance_state(
        self, repository, user
    ):
        repository.delete(user)

        assert inspect(user).deleted

    def test_delete_already_deleted_instance(
        self, repository, user
    ):
        repository.delete(user)

        with pytest.raises(ValueError):
            repository.delete(user)


# ============================================================
# Count operations
# ============================================================


class TestRepositoryCount:

    def test_count_returns_integer(
        self, repository
    ):
        result = repository.count()

        assert isinstance(result, int)
        assert result >= 0

    def test_count_increases_after_create(
        self, repository, user_data
    ):
        initial = repository.count()

        repository.create(user_data)

        assert repository.count() == initial + 1

    def test_count_decreases_after_delete(
        self, repository, user
    ):
        initial = repository.count()

        repository.delete(user)

        assert repository.count() == initial - 1

    def test_count_multiple_creations(
        self, repository, user_data
    ):
        initial = repository.count()

        for _ in range(3):
            repository.create({
                **user_data,
                "email": f"{uuid4().hex}@example.com",
            })

        assert repository.count() == initial + 3


# ============================================================
# Existence operations
# ============================================================


class TestRepositoryExists:

    def test_existing_user(
        self, repository, user
    ):
        assert repository.exists(user.id) is True

    def test_nonexistent_user(
        self, repository
    ):
        assert repository.exists(uuid4()) is False

    def test_deleted_user(
        self, repository, user
    ):
        user_id = user.id

        repository.delete(user)

        assert repository.exists(user_id) is False


# ============================================================
# Instance validation
# ============================================================


class TestRepositoryInstanceValidation:

    def test_update_transient_instance(
        self, repository, user_data
    ):
        instance = User(**user_data)

        with pytest.raises(ValueError):
            repository.update(
                instance,
                {"full_name": "Invalid"},
            )

    def test_delete_transient_instance(
        self, repository, user_data
    ):
        instance = User(**user_data)

        with pytest.raises(ValueError):
            repository.delete(instance)

    def test_update_detached_instance(
        self, repository, user
    ):
        repository.session.expunge(user)

        assert inspect(user).detached

        with pytest.raises(ValueError):
            repository.update(
                user,
                {"full_name": "Invalid"},
            )

    def test_delete_detached_instance(
        self, repository, user
    ):
        repository.session.expunge(user)

        with pytest.raises(ValueError):
            repository.delete(user)

    def test_update_wrong_model(
        self, repository
    ):
        instance = DataSource()

        with pytest.raises(TypeError):
            repository.update(
                instance,
                {"full_name": "Invalid"},
            )

    def test_delete_wrong_model(
        self, repository
    ):
        instance = DataSource()

        with pytest.raises(TypeError):
            repository.delete(instance)

    def test_update_deleted_instance(
        self, repository, user
    ):
        repository.delete(user)

        with pytest.raises(ValueError):
            repository.update(
                user,
                {"full_name": "Invalid"},
            )

    def test_update_pending_instance(
        self, repository, user_data
    ):
        instance = User(**user_data)

        repository.session.add(instance)

        assert inspect(instance).pending

        with pytest.raises(ValueError):
            repository.update(
                instance,
                {"full_name": "Invalid"},
            )

    def test_delete_pending_instance(
        self, repository, user_data
    ):
        instance = User(**user_data)

        repository.session.add(instance)

        with pytest.raises(ValueError):
            repository.delete(instance)
