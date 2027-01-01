
"""Repository transaction ownership and atomicity tests."""

from unittest.mock import patch
from uuid import uuid4

import pytest

from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import engine
from app.models.user import User
from app.models.data_source import DataSource
from app.repositories import BaseRepository


# ============================================================
# Test repositories
# ============================================================


class SampleUserRepository(BaseRepository[User]):

    updatable_fields = frozenset({
        "full_name",
        "email",
    })

    def __init__(self, session):
        super().__init__(session, User)


class SampleDataSourceRepository(
    BaseRepository[DataSource]
):

    updatable_fields = frozenset({
        "name",
        "description",
        "is_active",
    })

    def __init__(self, session):
        super().__init__(session, DataSource)


# ============================================================
# Fixtures and helpers
# ============================================================


@pytest.fixture
def repository(db_session):
    return SampleUserRepository(db_session)


@pytest.fixture
def source_repository(db_session):
    return SampleDataSourceRepository(db_session)


def make_user_data():
    return {
        "full_name": "Transaction Test User",
        "email": f"{uuid4().hex}@example.com",
        "hashed_password": "test-password-hash",
    }


@pytest.fixture
def user(repository):
    return repository.create(make_user_data())


class SimulatedFailure(Exception):
    """Controlled failure used to test atomicity."""


# ============================================================
# Transaction ownership
# ============================================================


class TestTransactionOwnership:

    def test_create_does_not_commit(
        self, repository
    ):
        with patch.object(
            repository.session,
            "commit",
        ) as commit:

            repository.create(make_user_data())

            commit.assert_not_called()

    def test_update_does_not_commit(
        self, repository, user
    ):
        with patch.object(
            repository.session,
            "commit",
        ) as commit:

            repository.update(
                user,
                {"full_name": "Updated Name"},
            )

            commit.assert_not_called()

    def test_delete_does_not_commit(
        self, repository, user
    ):
        with patch.object(
            repository.session,
            "commit",
        ) as commit:

            repository.delete(user)

            commit.assert_not_called()

    def test_create_does_not_rollback(
        self, repository
    ):
        with patch.object(
            repository.session,
            "rollback",
        ) as rollback:

            repository.create(make_user_data())

            rollback.assert_not_called()

    def test_update_does_not_rollback(
        self, repository, user
    ):
        with patch.object(
            repository.session,
            "rollback",
        ) as rollback:

            repository.update(
                user,
                {"full_name": "Updated Name"},
            )

            rollback.assert_not_called()

    def test_delete_does_not_rollback(
        self, repository, user
    ):
        with patch.object(
            repository.session,
            "rollback",
        ) as rollback:

            repository.delete(user)

            rollback.assert_not_called()

    def test_read_operations_do_not_end_transaction(
        self, repository, user
    ):
        with (
            patch.object(
                repository.session,
                "commit",
            ) as commit,
            patch.object(
                repository.session,
                "rollback",
            ) as rollback,
        ):

            repository.get_by_id(user.id)
            repository.get_all()
            repository.count()
            repository.exists(user.id)

            commit.assert_not_called()
            rollback.assert_not_called()


# ============================================================
# Rollback behavior
# ============================================================


class TestRollbackBehavior:

    def test_create_rollback(
        self, repository
    ):
        transaction = (
            repository.session.begin_nested()
        )

        user = repository.create(make_user_data())
        user_id = user.id

        assert repository.exists(user_id)

        transaction.rollback()

        assert repository.get_by_id(user_id) is None
        assert not repository.exists(user_id)

    def test_update_rollback(
        self, repository, user
    ):
        original_name = user.full_name

        transaction = (
            repository.session.begin_nested()
        )

        repository.update(
            user,
            {"full_name": "Temporary Name"},
        )

        assert user.full_name == "Temporary Name"

        transaction.rollback()

        assert user.full_name == original_name

    def test_delete_rollback(
        self, repository, user
    ):
        user_id = user.id

        transaction = (
            repository.session.begin_nested()
        )

        repository.delete(user)

        assert not repository.exists(user_id)

        transaction.rollback()

        restored = repository.get_by_id(user_id)

        assert restored is not None
        assert restored.id == user_id

    def test_multiple_creates_rollback(
        self, repository
    ):
        initial_count = repository.count()

        transaction = (
            repository.session.begin_nested()
        )

        users = [
            repository.create(make_user_data())
            for _ in range(5)
        ]

        user_ids = [user.id for user in users]

        assert repository.count() == initial_count + 5

        transaction.rollback()

        assert repository.count() == initial_count

        for user_id in user_ids:
            assert not repository.exists(user_id)

    def test_count_restored_after_delete_rollback(
        self, repository, user
    ):
        initial_count = repository.count()

        transaction = (
            repository.session.begin_nested()
        )

        repository.delete(user)

        assert repository.count() == initial_count - 1

        transaction.rollback()

        assert repository.count() == initial_count


# ============================================================
# Cross-repository atomicity
# ============================================================


class TestRepositoryAtomicity:

    def test_create_related_records_successfully(
        self,
        repository,
        source_repository,
    ):
        with repository.session.begin_nested():

            user = repository.create(make_user_data())

            source = source_repository.create({
                "user_id": user.id,
                "name": "Atomic Data Source",
                "source_type": "manual",
                "configuration": {},
            })

        assert repository.exists(user.id)
        assert source_repository.exists(source.id)
        assert source.user_id == user.id

    def test_related_creates_rollback_together(
        self,
        repository,
        source_repository,
    ):
        user_id = uuid4()
        source_id = uuid4()

        with pytest.raises(SimulatedFailure):

            with repository.session.begin_nested():

                repository.create({
                    **make_user_data(),
                    "id": user_id,
                })

                source_repository.create({
                    "id": source_id,
                    "user_id": user_id,
                    "name": "Temporary Source",
                    "source_type": "manual",
                    "configuration": {},
                })

                raise SimulatedFailure()

        assert not repository.exists(user_id)
        assert not source_repository.exists(source_id)

    def test_constraint_failure_reverses_related_create(
        self,
        repository,
        source_repository,
    ):
        user_id = uuid4()

        with pytest.raises(IntegrityError):

            with repository.session.begin_nested():

                repository.create({
                    **make_user_data(),
                    "id": user_id,
                })

                source_repository.create({
                    "user_id": user_id,
                    "name": "Invalid Source",
                    "source_type": "invalid_type",
                    "configuration": {},
                })

        assert not repository.exists(user_id)

    def test_create_and_update_rollback_together(
        self,
        repository,
        source_repository,
        user,
    ):
        original_name = user.full_name
        source_id = uuid4()

        with pytest.raises(SimulatedFailure):

            with repository.session.begin_nested():

                repository.update(
                    user,
                    {"full_name": "Temporary Name"},
                )

                source_repository.create({
                    "id": source_id,
                    "user_id": user.id,
                    "name": "Temporary Source",
                    "source_type": "manual",
                    "configuration": {},
                })

                raise SimulatedFailure()

        assert user.full_name == original_name
        assert not source_repository.exists(source_id)

    def test_create_and_delete_rollback_together(
        self,
        repository,
        user,
    ):
        original_id = user.id
        new_id = uuid4()

        with pytest.raises(SimulatedFailure):

            with repository.session.begin_nested():

                repository.delete(user)

                repository.create({
                    **make_user_data(),
                    "id": new_id,
                })

                raise SimulatedFailure()

        assert repository.exists(original_id)
        assert not repository.exists(new_id)


# ============================================================
# Savepoint recovery
# ============================================================


class TestSavepointRecovery:

    def test_duplicate_email_recovery(
        self, repository
    ):
        data = make_user_data()

        original = repository.create(data)

        with pytest.raises(IntegrityError):

            with repository.session.begin_nested():
                repository.create(data)

        assert repository.session.is_active
        assert repository.exists(original.id)

        new_user = repository.create(make_user_data())

        assert repository.exists(new_user.id)

    def test_failed_update_restores_original_email(
        self, repository
    ):
        first = repository.create(make_user_data())
        second = repository.create(make_user_data())

        original_email = second.email

        with pytest.raises(IntegrityError):

            with repository.session.begin_nested():

                repository.update(
                    second,
                    {"email": first.email},
                )

        assert repository.session.is_active
        assert second.email == original_email

    def test_outer_changes_survive_failed_savepoint(
        self, repository
    ):
        original = repository.create(make_user_data())

        original_id = original.id

        with pytest.raises(IntegrityError):

            with repository.session.begin_nested():

                repository.create({
                    **make_user_data(),
                    "email": original.email,
                })

        assert repository.exists(original_id)

    def test_successful_savepoint_preserves_changes(
        self, repository
    ):
        with repository.session.begin_nested():

            user = repository.create(make_user_data())
            user_id = user.id

        assert repository.exists(user_id)
        assert repository.session.in_transaction()


# ============================================================
# Session ownership and isolation
# ============================================================


class TestSessionIsolation:

    def test_update_rejects_foreign_session_instance(
        self, repository, user
    ):
        with Session(bind=engine) as other_session:

            other_repository = SampleUserRepository(
                other_session
            )

            assert inspect(user).session is not other_session

            with pytest.raises(ValueError):

                other_repository.update(
                    user,
                    {"full_name": "Invalid Update"},
                )

    def test_delete_rejects_foreign_session_instance(
        self, repository, user
    ):
        with Session(bind=engine) as other_session:

            other_repository = SampleUserRepository(
                other_session
            )

            with pytest.raises(ValueError):
                other_repository.delete(user)

    def test_uncommitted_record_is_not_visible(
        self, repository
    ):
        user = repository.create(make_user_data())
        user_id = user.id

        with Session(bind=engine) as other_session:

            other_repository = SampleUserRepository(
                other_session
            )

            assert other_repository.get_by_id(
                user_id
            ) is None

            assert not other_repository.exists(user_id)

    def test_same_session_repositories_share_changes(
        self, repository
    ):
        second_repository = SampleUserRepository(
            repository.session
        )

        user = repository.create(make_user_data())

        assert second_repository.exists(user.id)

        assert second_repository.get_by_id(
            user.id
        ) is user

    def test_rolled_back_record_is_not_visible(
        self, repository
    ):
        transaction = (
            repository.session.begin_nested()
        )

        user = repository.create(make_user_data())
        user_id = user.id

        transaction.rollback()

        with Session(bind=engine) as other_session:

            result = other_session.scalar(
                select(User).where(User.id == user_id)
            )

            assert result is None
