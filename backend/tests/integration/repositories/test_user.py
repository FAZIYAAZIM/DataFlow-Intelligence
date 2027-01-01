"""Integration tests for UserRepository."""

from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy import inspect

from app.models.user import User
from app.repositories import (
    BaseRepository,
    PageResult,
    UserRepository,
)


@pytest.fixture
def repository(db_session):
    return UserRepository(db_session)


@pytest.fixture
def prefix():
    return uuid4().hex


def create_user(
    repository,
    prefix,
    name="Alice",
    *,
    is_active=True,
    is_superuser=False,
):
    return repository.create({
        "full_name": f"{prefix} {name}",
        "email": f"{prefix}.{uuid4().hex}@example.com",
        "hashed_password": "test-only-password-hash",
        "is_active": is_active,
        "is_superuser": is_superuser,
    })


@pytest.fixture
def users(repository, prefix):
    return [
        create_user(repository, prefix, "Alice"),
        create_user(
            repository, prefix, "Bob",
            is_active=False,
        ),
        create_user(
            repository, prefix, "Charlie",
            is_superuser=True,
        ),
        create_user(
            repository, prefix, "David",
            is_active=False,
            is_superuser=True,
        ),
        create_user(repository, prefix, "Eve"),
    ]


# ============================================================
# Architecture and repository policies
# ============================================================

class TestRepositoryArchitecture:

    def test_inheritance(self):
        assert issubclass(
            UserRepository,
            BaseRepository,
        )

    def test_model(self, repository):
        assert repository.model is User

    def test_update_allowlist(self):
        assert UserRepository.updatable_fields == frozenset({
            "full_name",
            "email",
        })

    def test_sort_allowlist(self):
        assert UserRepository.sortable_fields == frozenset({
            "id",
            "full_name",
            "email",
            "is_active",
            "is_superuser",
            "created_at",
            "updated_at",
        })

    @pytest.mark.parametrize("field", [
        "id",
        "hashed_password",
        "is_active",
        "is_superuser",
        "created_at",
        "updated_at",
        "password",
        "unknown_field",
    ])
    def test_protected_update_fields(
        self, repository, users, field
    ):
        with pytest.raises(ValueError):
            repository.update(
                users[0],
                {field: "forbidden"},
            )

    def test_allowed_update(self, repository, users):
        updated = repository.update(
            users[0],
            {"full_name": "Updated Name"},
        )

        assert updated.full_name == "Updated Name"


# ============================================================
# Email lookup
# ============================================================

class TestEmailLookup:

    def test_get_by_email(self, repository, users):
        result = repository.get_by_email(users[0].email)

        assert result is users[0]

    def test_missing_email(self, repository):
        assert repository.get_by_email(
            f"{uuid4().hex}@example.com"
        ) is None

    def test_inactive_email_lookup(
        self, repository, users
    ):
        assert repository.get_by_email(
            users[1].email
        ) is users[1]

    def test_exact_email_matching(
        self, repository, users
    ):
        assert repository.get_by_email(
            users[0].email.upper()
        ) is None

    def test_email_exists(self, repository, users):
        assert repository.email_exists(
            users[0].email
        ) is True

    def test_email_does_not_exist(self, repository):
        assert repository.email_exists(
            f"{uuid4().hex}@example.com"
        ) is False

    def test_exclude_current_user(
        self, repository, users
    ):
        assert repository.email_exists(
            users[0].email,
            exclude_user_id=users[0].id,
        ) is False

    def test_exclude_other_user(
        self, repository, users
    ):
        assert repository.email_exists(
            users[0].email,
            exclude_user_id=users[1].id,
        ) is True

    def test_duplicate_email_constraint(
        self, repository, users, db_session
    ):
        with pytest.raises(IntegrityError):
            with db_session.begin_nested():
                repository.create({
                    "full_name": "Duplicate User",
                    "email": users[0].email,
                    "hashed_password": "test-hash",
                })

        assert repository.email_exists(
            users[0].email
        )


# ============================================================
# Active account lookup
# ============================================================

class TestActiveAccountLookup:

    def test_active_by_id(self, repository, users):
        assert repository.get_active_by_id(
            users[0].id
        ) is users[0]

    def test_inactive_by_id(self, repository, users):
        assert repository.get_active_by_id(
            users[1].id
        ) is None

    def test_missing_id(self, repository):
        assert repository.get_active_by_id(
            uuid4()
        ) is None

    def test_active_by_email(self, repository, users):
        assert repository.get_active_by_email(
            users[0].email
        ) is users[0]

    def test_inactive_by_email(self, repository, users):
        assert repository.get_active_by_email(
            users[1].email
        ) is None

    def test_missing_active_email(self, repository):
        assert repository.get_active_by_email(
            f"{uuid4().hex}@example.com"
        ) is None


# ============================================================
# Search and wildcard handling
# ============================================================

class TestUserSearch:

    def test_search_result_type(
        self, repository, users, prefix
    ):
        result = repository.search_users(prefix)

        assert isinstance(result, PageResult)
        assert result.total == 5

    def test_search_by_name(
        self, repository, users, prefix
    ):
        result = repository.search_users(
            f"{prefix} Alice"
        )

        assert result.items == [users[0]]

    def test_search_by_email(
        self, repository, users
    ):
        result = repository.search_users(
            users[2].email
        )

        assert result.items == [users[2]]

    def test_case_insensitive_search(
        self, repository, users, prefix
    ):
        result = repository.search_users(
            f"{prefix} ALICE".upper()
        )

        assert result.items == [users[0]]

    def test_search_trims_whitespace(
        self, repository, users, prefix
    ):
        result = repository.search_users(
            f"  {prefix} Alice  "
        )

        assert result.items == [users[0]]

    def test_search_no_match(self, repository):
        result = repository.search_users(
            uuid4().hex
        )

        assert result.items == []
        assert result.total == 0

    def test_search_active(
        self, repository, users, prefix
    ):
        result = repository.search_users(
            prefix,
            is_active=True,
        )

        assert result.total == 3
        assert all(u.is_active for u in result.items)

    def test_search_inactive(
        self, repository, users, prefix
    ):
        result = repository.search_users(
            prefix,
            is_active=False,
        )

        assert result.total == 2
        assert all(
            not u.is_active for u in result.items
        )

    @pytest.mark.parametrize("character", [
        "%",
        "_",
        "/",
    ])
    def test_literal_wildcard_search(
        self, repository, prefix, character
    ):
        target = create_user(
            repository,
            prefix,
            f"Literal{character}Value",
        )

        create_user(
            repository,
            prefix,
            "LiteralXValue",
        )

        result = repository.search_users(
            f"{prefix} Literal{character}Value"
        )

        assert result.items == [target]

    def test_sql_like_input_is_literal(
        self, repository, prefix
    ):
        value = "' OR 1=1 --"

        target = create_user(
            repository,
            prefix,
            value,
        )

        result = repository.search_users(
            f"{prefix} {value}"
        )

        assert result.items == [target]

    @pytest.mark.parametrize("search", [
        "",
        " ",
        "\t\n",
        "x" * 256,
        123,
        True,
        [],
        {},
    ])
    def test_invalid_search(
        self, repository, search
    ):
        with pytest.raises(ValueError):
            repository.search_users(search)

    def test_maximum_search_length(self, repository):
        result = repository.search_users(
            "x" * 255
        )

        assert isinstance(result, PageResult)


# ============================================================
# Filtering
# ============================================================

class TestUserFiltering:

    @pytest.mark.parametrize(
        "is_active,is_superuser,expected_count",
        [
            (None, None, 5),
            (True, None, 3),
            (False, None, 2),
            (None, True, 2),
            (None, False, 3),
            (True, True, 1),
            (True, False, 2),
            (False, True, 1),
            (False, False, 1),
        ],
    )
    def test_combined_filters(
        self,
        repository,
        users,
        prefix,
        is_active,
        is_superuser,
        expected_count,
    ):
        result = repository.list_users(
            search=prefix,
            is_active=is_active,
            is_superuser=is_superuser,
        )

        assert result.total == expected_count
        assert len(result.items) == expected_count

        for user in result.items:
            if is_active is not None:
                assert user.is_active is is_active

            if is_superuser is not None:
                assert user.is_superuser is is_superuser

    @pytest.mark.parametrize("value", [
        0,
        1,
        "true",
        "false",
        [],
        {},
    ])
    def test_invalid_active_filter(
        self, repository, value
    ):
        with pytest.raises(ValueError):
            repository.list_users(is_active=value)

    @pytest.mark.parametrize("value", [
        0,
        1,
        "true",
        "false",
        [],
        {},
    ])
    def test_invalid_superuser_filter(
        self, repository, value
    ):
        with pytest.raises(ValueError):
            repository.list_users(is_superuser=value)

    def test_no_matching_filters(
        self, repository, users, prefix
    ):
        result = repository.list_users(
            search=f"{prefix} Alice",
            is_superuser=True,
        )

        assert result.total == 0
        assert result.items == []


# ============================================================
# Sorting
# ============================================================

class TestUserSorting:

    @pytest.mark.parametrize("field", [
        "id",
        "full_name",
        "email",
        "is_active",
        "is_superuser",
        "created_at",
        "updated_at",
    ])
    @pytest.mark.parametrize("order", [
        "asc",
        "desc",
    ])
    def test_supported_sorting(
        self,
        repository,
        users,
        prefix,
        field,
        order,
    ):
        result = repository.list_users(
            search=prefix,
            sort_by=field,
            sort_order=order,
        )

        values = [
            getattr(user, field)
            for user in result.items
        ]

        assert len(values) == 5
        assert values == sorted(
            values,
            reverse=(order == "desc"),
        )

    @pytest.mark.parametrize("field", [
        "hashed_password",
        "password",
        "unknown_field",
        "__dict__",
        "email DESC",
        "",
    ])
    def test_invalid_sort_field(
        self, repository, field
    ):
        with pytest.raises(ValueError):
            repository.list_users(sort_by=field)

    @pytest.mark.parametrize("order", [
        "ASC",
        "DESC",
        "ascending",
        "",
        None,
        1,
    ])
    def test_invalid_sort_order(
        self, repository, order
    ):
        with pytest.raises(ValueError):
            repository.list_users(sort_order=order)

    @pytest.mark.parametrize("order", [
        "asc",
        "desc",
    ])
    def test_deterministic_tie_breaking(
        self,
        repository,
        users,
        prefix,
        order,
    ):
        result = repository.list_users(
            search=prefix,
            sort_by="is_active",
            sort_order=order,
        )

        for active in (True, False):
            ids = [
                user.id
                for user in result.items
                if user.is_active is active
            ]

            assert ids == sorted(ids)


# ============================================================
# Pagination
# ============================================================

class TestUserPagination:

    @pytest.mark.parametrize(
        "limit,offset,count,has_next,has_previous",
        [
            (2, 0, 2, True, False),
            (2, 2, 2, True, True),
            (2, 4, 1, False, True),
            (2, 5, 0, False, True),
            (2, 100, 0, False, True),
            (5, 0, 5, False, False),
            (100, 0, 5, False, False),
        ],
    )
    def test_pagination(
        self,
        repository,
        users,
        prefix,
        limit,
        offset,
        count,
        has_next,
        has_previous,
    ):
        result = repository.list_users(
            search=prefix,
            limit=limit,
            offset=offset,
            sort_by="full_name",
            sort_order="asc",
        )

        assert result.total == 5
        assert len(result.items) == count
        assert result.limit == limit
        assert result.offset == offset
        assert result.has_next is has_next
        assert result.has_previous is has_previous

        assert result.total_pages == (
            5 + limit - 1
        ) // limit

    def test_no_page_overlap(
        self, repository, users, prefix
    ):
        first = repository.list_users(
            search=prefix,
            limit=2,
            offset=0,
            sort_by="full_name",
        )

        second = repository.list_users(
            search=prefix,
            limit=2,
            offset=2,
            sort_by="full_name",
        )

        assert {
            u.id for u in first.items
        }.isdisjoint({
            u.id for u in second.items
        })

    @pytest.mark.parametrize("limit", [
        0,
        -1,
        101,
        True,
        1.5,
        "10",
        None,
    ])
    def test_invalid_limit(
        self, repository, limit
    ):
        with pytest.raises(ValueError):
            repository.list_users(limit=limit)

    @pytest.mark.parametrize("offset", [
        -1,
        2147483648,
        True,
        1.5,
        "10",
        None,
    ])
    def test_invalid_offset(
        self, repository, offset
    ):
        with pytest.raises(ValueError):
            repository.list_users(offset=offset)


# ============================================================
# Account state management
# ============================================================

class TestAccountState:

    def test_activate(self, repository, users):
        result = repository.activate(users[1])

        assert result is users[1]
        assert result.is_active is True

    def test_deactivate(self, repository, users):
        result = repository.deactivate(users[0])

        assert result is users[0]
        assert result.is_active is False

    def test_activate_already_active(
        self, repository, users
    ):
        assert repository.activate(
            users[0]
        ).is_active is True

    def test_deactivate_already_inactive(
        self, repository, users
    ):
        assert repository.deactivate(
            users[1]
        ).is_active is False

    def test_deactivation_affects_lookup(
        self, repository, users
    ):
        repository.deactivate(users[0])

        assert repository.get_active_by_id(
            users[0].id
        ) is None

        assert repository.get_active_by_email(
            users[0].email
        ) is None

    def test_reactivation_affects_lookup(
        self, repository, users
    ):
        repository.activate(users[1])

        assert repository.get_active_by_id(
            users[1].id
        ) is users[1]

    def test_state_change_preserves_role(
        self, repository, users
    ):
        repository.deactivate(users[2])

        assert users[2].is_superuser is True

    @pytest.mark.parametrize("method", [
        "activate",
        "deactivate",
    ])
    def test_transient_user_rejected(
        self, repository, method
    ):
        with pytest.raises(ValueError):
            getattr(repository, method)(User())

    @pytest.mark.parametrize("method", [
        "activate",
        "deactivate",
    ])
    def test_wrong_model_rejected(
        self, repository, method
    ):
        with pytest.raises(TypeError):
            getattr(repository, method)(object())

    @pytest.mark.parametrize("method", [
        "activate",
        "deactivate",
    ])
    def test_detached_user_rejected(
        self, repository, users, db_session, method
    ):
        db_session.expunge(users[0])

        with pytest.raises(ValueError):
            getattr(repository, method)(users[0])


# ============================================================
# Password hash management
# ============================================================

class TestPasswordHashManagement:

    def test_update_password_hash(
        self, repository, users
    ):
        result = repository.update_password_hash(
            users[0],
            "new-test-password-hash",
        )

        assert result is users[0]
        assert result.hashed_password == (
            "new-test-password-hash"
        )

    def test_hash_persisted(
        self, repository, users, db_session
    ):
        user_id = users[0].id

        repository.update_password_hash(
            users[0],
            "persisted-test-hash",
        )

        db_session.expire_all()

        result = repository.get_by_id(user_id)

        assert result.hashed_password == (
            "persisted-test-hash"
        )

    def test_maximum_hash_length(
        self, repository, users
    ):
        value = "x" * 255

        result = repository.update_password_hash(
            users[0],
            value,
        )

        assert result.hashed_password == value

    @pytest.mark.parametrize("value", [
        "",
        " ",
        "\t\n",
        "x" * 256,
        None,
        123,
        True,
        [],
        {},
        b"test",
        "hash\x00value",
        "\ud800",
    ])
    def test_invalid_hash_rejected(
        self, repository, users, value
    ):
        original = users[0].hashed_password

        with pytest.raises(ValueError):
            repository.update_password_hash(
                users[0],
                value,
            )

        assert users[0].hashed_password == original

    def test_hash_update_preserves_other_fields(
        self, repository, users
    ):
        user = users[0]

        original = (
            user.id,
            user.email,
            user.full_name,
            user.is_active,
            user.is_superuser,
        )

        repository.update_password_hash(
            user,
            "replacement-test-hash",
        )

        assert (
            user.id,
            user.email,
            user.full_name,
            user.is_active,
            user.is_superuser,
        ) == original

    def test_transient_user_rejected(self, repository):
        with pytest.raises(ValueError):
            repository.update_password_hash(
                User(),
                "test-hash",
            )

    def test_wrong_model_rejected(self, repository):
        with pytest.raises(TypeError):
            repository.update_password_hash(
                object(),
                "test-hash",
            )

    def test_detached_user_rejected(
        self, repository, users, db_session
    ):
        db_session.expunge(users[0])

        with pytest.raises(ValueError):
            repository.update_password_hash(
                users[0],
                "test-hash",
            )


# ============================================================
# Transaction ownership and rollback
# ============================================================

class TestUserTransactions:

    @pytest.mark.parametrize("method", [
        "activate",
        "deactivate",
        "update_password_hash",
    ])
    def test_no_internal_commit_or_rollback(
        self,
        repository,
        users,
        db_session,
        method,
    ):
        args = (
            (users[0], "replacement-test-hash")
            if method == "update_password_hash"
            else (users[0],)
        )

        with (
            patch.object(db_session, "commit") as commit,
            patch.object(db_session, "rollback") as rollback,
        ):
            getattr(repository, method)(*args)

            commit.assert_not_called()
            rollback.assert_not_called()

    def test_activation_rollback(
        self, repository, users, db_session
    ):
        transaction = db_session.begin_nested()

        repository.activate(users[1])

        assert users[1].is_active is True

        transaction.rollback()

        assert users[1].is_active is False

    def test_deactivation_rollback(
        self, repository, users, db_session
    ):
        transaction = db_session.begin_nested()

        repository.deactivate(users[0])

        assert users[0].is_active is False

        transaction.rollback()

        assert users[0].is_active is True

    def test_password_hash_rollback(
        self, repository, users, db_session
    ):
        original = users[0].hashed_password

        transaction = db_session.begin_nested()

        repository.update_password_hash(
            users[0],
            "temporary-test-hash",
        )

        transaction.rollback()

        assert users[0].hashed_password == original

    def test_multiple_changes_rollback(
        self, repository, users, db_session
    ):
        original_hash = users[0].hashed_password

        transaction = db_session.begin_nested()

        repository.deactivate(users[0])

        repository.update_password_hash(
            users[0],
            "temporary-test-hash",
        )

        transaction.rollback()

        assert users[0].is_active is True
        assert users[0].hashed_password == original_hash

    def test_updated_user_remains_persistent(
        self, repository, users
    ):
        result = repository.deactivate(users[0])

        assert inspect(result).persistent
