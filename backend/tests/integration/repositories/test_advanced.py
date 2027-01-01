
"""Advanced repository integration tests."""

from unittest.mock import patch
from uuid import uuid4

import pytest

from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError, MultipleResultsFound

from app.models.user import User
from app.models.data_source import DataSource
from app.repositories import BaseRepository, PageResult


# ============================================================
# Test repositories
# ============================================================


class SampleUserRepository(BaseRepository[User]):

    updatable_fields = frozenset({
        "full_name",
        "email",
    })

    sortable_fields = frozenset({
        "id",
        "full_name",
        "email",
        "created_at",
        "updated_at",
        "is_active",
    })

    def __init__(self, session):
        super().__init__(session, User)


class SampleDataSourceRepository(
    BaseRepository[DataSource]
):

    sortable_fields = frozenset({
        "id",
        "name",
        "description",
        "created_at",
    })

    def __init__(self, session):
        super().__init__(session, DataSource)


# ============================================================
# Fixtures and helpers
# ============================================================


@pytest.fixture
def repository(db_session):
    return SampleUserRepository(db_session)


def make_user_data(**overrides):

    return {
        "full_name": "Advanced Test User",
        "email": f"{uuid4().hex}@example.com",
        "hashed_password": "test-password-hash",
        **overrides,
    }


@pytest.fixture
def sample_users(repository):

    return repository.add_all([
        make_user_data(
            full_name="Alice",
            is_active=True,
        ),
        make_user_data(
            full_name="Bob",
            is_active=False,
        ),
        make_user_data(
            full_name="Charlie",
            is_active=True,
        ),
        make_user_data(
            full_name="David",
            is_active=False,
        ),
        make_user_data(
            full_name="Eve",
            is_active=True,
        ),
    ])


@pytest.fixture
def scope(sample_users):

    return User.id.in_([
        user.id for user in sample_users
    ])


# ============================================================
# Find one
# ============================================================


class TestFindOne:

    def test_find_by_email(
        self, repository, sample_users
    ):
        expected = sample_users[0]

        result = repository.find_one(
            User.email == expected.email
        )

        assert result is expected

    def test_find_missing_record(
        self, repository
    ):
        result = repository.find_one(
            User.id == uuid4()
        )

        assert result is None

    def test_find_multiple_conditions(
        self, repository, scope
    ):
        result = repository.find_one(
            scope,
            User.full_name == "Alice",
            User.is_active.is_(True),
        )

        assert result is not None
        assert result.full_name == "Alice"

    def test_multiple_matches_raise_error(
        self, repository, scope
    ):
        with pytest.raises(MultipleResultsFound):

            repository.find_one(
                scope,
                User.is_active.is_(True),
            )


# ============================================================
# Find many and filtering
# ============================================================


class TestFindMany:

    def test_find_all_matching_records(
        self, repository, scope
    ):
        result = repository.find_many(scope)

        assert len(result) == 5

    def test_filter_active_users(
        self, repository, scope
    ):
        result = repository.find_many(
            scope,
            User.is_active.is_(True),
        )

        assert len(result) == 3
        assert all(user.is_active for user in result)

    def test_filter_inactive_users(
        self, repository, scope
    ):
        result = repository.find_many(
            scope,
            User.is_active.is_(False),
        )

        assert len(result) == 2
        assert all(
            not user.is_active for user in result
        )

    def test_multiple_filters(
        self, repository, scope
    ):
        result = repository.find_many(
            scope,
            User.is_active.is_(True),
            User.full_name == "Charlie",
        )

        assert len(result) == 1
        assert result[0].full_name == "Charlie"

    def test_no_matching_records(
        self, repository
    ):
        result = repository.find_many(
            User.id == uuid4()
        )

        assert result == []

    def test_case_insensitive_search(
        self, repository, scope
    ):
        result = repository.find_many(
            scope,
            User.full_name.ilike("%alice%"),
        )

        assert len(result) == 1
        assert result[0].full_name == "Alice"

    def test_filter_with_limit(
        self, repository, scope
    ):
        result = repository.find_many(
            scope,
            limit=2,
        )

        assert len(result) == 2

    def test_filter_with_offset(
        self, repository, scope
    ):
        result = repository.find_many(
            scope,
            limit=2,
            offset=2,
            sort_by="full_name",
        )

        assert [
            user.full_name for user in result
        ] == ["Charlie", "David"]

    def test_parameterized_filter(
        self, repository, scope
    ):
        result = repository.find_many(
            scope,
            User.full_name == "' OR '1'='1",
        )

        assert result == []


# ============================================================
# Sorting
# ============================================================


class TestRepositorySorting:

    def test_ascending_sort(
        self, repository, scope
    ):
        result = repository.find_many(
            scope,
            sort_by="full_name",
            sort_order="asc",
        )

        assert [
            user.full_name for user in result
        ] == [
            "Alice",
            "Bob",
            "Charlie",
            "David",
            "Eve",
        ]

    def test_descending_sort(
        self, repository, scope
    ):
        result = repository.find_many(
            scope,
            sort_by="full_name",
            sort_order="desc",
        )

        assert [
            user.full_name for user in result
        ] == [
            "Eve",
            "David",
            "Charlie",
            "Bob",
            "Alice",
        ]

    def test_primary_key_sort(
        self, repository, scope
    ):
        result = repository.find_many(
            scope,
            sort_by="id",
        )

        ids = [user.id for user in result]

        assert ids == sorted(ids)

    def test_descending_primary_key_sort(
        self, repository, scope
    ):
        result = repository.find_many(
            scope,
            sort_by="id",
            sort_order="desc",
        )

        ids = [user.id for user in result]

        assert ids == sorted(ids, reverse=True)

    @pytest.mark.parametrize(
        "sort_order",
        ["asc", "desc"],
    )
    def test_deterministic_secondary_sort(
        self, repository, sort_order
    ):
        users = repository.add_all([
            make_user_data(full_name="Same Name")
            for _ in range(5)
        ])

        result = repository.find_many(
            User.id.in_([
                user.id for user in users
            ]),
            sort_by="full_name",
            sort_order=sort_order,
        )

        ids = [user.id for user in result]

        assert ids == sorted(ids)

    @pytest.mark.parametrize(
        "sort_by",
        [
            "hashed_password",
            "unknown_field",
            "__dict__",
            "password",
            "",
            "email DESC",
        ],
    )
    def test_invalid_sort_field(
        self, repository, sort_by
    ):
        with pytest.raises(
            ValueError,
            match="Unsupported sorting field",
        ):
            repository.find_many(
                sort_by=sort_by
            )

    @pytest.mark.parametrize(
        "sort_order",
        [
            "ascending",
            "descending",
            "ASC",
            "DESC",
            "",
            None,
            1,
        ],
    )
    def test_invalid_sort_order(
        self, repository, sort_order
    ):
        with pytest.raises(
            ValueError,
            match="sort_order",
        ):
            repository.find_many(
                sort_order=sort_order
            )

    def test_base_sort_allowlist(
        self, db_session
    ):
        repository = BaseRepository(
            db_session,
            User,
        )

        with pytest.raises(ValueError):

            repository.find_many(
                sort_by="email"
            )

    @pytest.mark.parametrize(
        "sort_order",
        ["asc", "desc"],
    )
    def test_null_values_sorted_last(
        self,
        repository,
        db_session,
        sort_order,
    ):
        user = repository.create(
            make_user_data()
        )

        source_repository = (
            SampleDataSourceRepository(
                db_session
            )
        )

        sources = source_repository.add_all([
            {
                "user_id": user.id,
                "name": "Source A",
                "description": "Alpha",
                "source_type": "manual",
                "configuration": {},
            },
            {
                "user_id": user.id,
                "name": "Source B",
                "description": None,
                "source_type": "manual",
                "configuration": {},
            },
            {
                "user_id": user.id,
                "name": "Source C",
                "description": "Charlie",
                "source_type": "manual",
                "configuration": {},
            },
        ])

        result = source_repository.find_many(
            DataSource.id.in_([
                source.id for source in sources
            ]),
            sort_by="description",
            sort_order=sort_order,
        )

        expected = (
            ["Alpha", "Charlie", None]
            if sort_order == "asc"
            else ["Charlie", "Alpha", None]
        )

        assert [
            source.description for source in result
        ] == expected


# ============================================================
# Filtered counting
# ============================================================


class TestCountWhere:

    def test_count_all_matching(
        self, repository, scope
    ):
        assert repository.count_where(scope) == 5

    def test_count_active(
        self, repository, scope
    ):
        assert repository.count_where(
            scope,
            User.is_active.is_(True),
        ) == 3

    def test_count_inactive(
        self, repository, scope
    ):
        assert repository.count_where(
            scope,
            User.is_active.is_(False),
        ) == 2

    def test_count_no_matches(
        self, repository
    ):
        assert repository.count_where(
            User.id == uuid4()
        ) == 0

    def test_count_without_conditions(
        self, repository
    ):
        assert (
            repository.count_where()
            == repository.count()
        )


# ============================================================
# Filtered existence
# ============================================================


class TestExistsWhere:

    def test_existing_condition(
        self, repository, scope
    ):
        assert repository.exists_where(
            scope,
            User.full_name == "Alice",
        ) is True

    def test_missing_condition(
        self, repository
    ):
        assert repository.exists_where(
            User.id == uuid4()
        ) is False

    def test_multiple_conditions(
        self, repository, scope
    ):
        assert repository.exists_where(
            scope,
            User.full_name == "Bob",
            User.is_active.is_(False),
        ) is True

    def test_conflicting_conditions(
        self, repository, scope
    ):
        assert repository.exists_where(
            scope,
            User.full_name == "Bob",
            User.is_active.is_(True),
        ) is False


# ============================================================
# Pagination
# ============================================================


class TestRepositoryPagination:

    def test_page_result_type(
        self, repository, scope
    ):
        page = repository.get_page(scope)

        assert isinstance(page, PageResult)

    def test_first_page(
        self, repository, scope
    ):
        page = repository.get_page(
            scope,
            limit=2,
            offset=0,
            sort_by="full_name",
        )

        assert page.total == 5
        assert page.limit == 2
        assert page.offset == 0
        assert page.total_pages == 3
        assert page.has_next is True
        assert page.has_previous is False

        assert [
            user.full_name for user in page.items
        ] == ["Alice", "Bob"]

    def test_middle_page(
        self, repository, scope
    ):
        page = repository.get_page(
            scope,
            limit=2,
            offset=2,
            sort_by="full_name",
        )

        assert len(page.items) == 2
        assert page.has_next is True
        assert page.has_previous is True

    def test_last_page(
        self, repository, scope
    ):
        page = repository.get_page(
            scope,
            limit=2,
            offset=4,
            sort_by="full_name",
        )

        assert len(page.items) == 1
        assert page.items[0].full_name == "Eve"
        assert page.has_next is False
        assert page.has_previous is True

    def test_empty_page(
        self, repository
    ):
        page = repository.get_page(
            User.id == uuid4()
        )

        assert page.items == []
        assert page.total == 0
        assert page.total_pages == 0
        assert page.has_next is False
        assert page.has_previous is False

    def test_offset_beyond_total(
        self, repository, scope
    ):
        page = repository.get_page(
            scope,
            limit=2,
            offset=100,
        )

        assert page.items == []
        assert page.total == 5
        assert page.has_next is False
        assert page.has_previous is True

    def test_filtered_page_total(
        self, repository, scope
    ):
        page = repository.get_page(
            scope,
            User.is_active.is_(True),
            limit=2,
        )

        assert page.total == 3
        assert len(page.items) == 2
        assert page.total_pages == 2

    def test_pages_do_not_overlap(
        self, repository, scope
    ):
        first = repository.get_page(
            scope,
            limit=2,
            offset=0,
        )

        second = repository.get_page(
            scope,
            limit=2,
            offset=2,
        )

        first_ids = {
            user.id for user in first.items
        }

        second_ids = {
            user.id for user in second.items
        }

        assert first_ids.isdisjoint(second_ids)

    @pytest.mark.parametrize(
        "limit",
        [0, -1, 101, True, 1.5, "10", None],
    )
    def test_invalid_page_limit(
        self, repository, limit
    ):
        with pytest.raises(
            ValueError,
            match="limit",
        ):
            repository.get_page(limit=limit)

    @pytest.mark.parametrize(
        "offset",
        [
            -1,
            2_147_483_648,
            True,
            1.5,
            "10",
            None,
        ],
    )
    def test_invalid_page_offset(
        self, repository, offset
    ):
        with pytest.raises(
            ValueError,
            match="offset",
        ):
            repository.get_page(offset=offset)


# ============================================================
# Bulk insertion
# ============================================================


class TestBulkInsertion:

    @pytest.mark.parametrize(
        "batch_size",
        [1, 10, 100, 1000],
    )
    def test_valid_batch_sizes(
        self, repository, batch_size
    ):
        initial_count = repository.count()

        records = [
            make_user_data()
            for _ in range(batch_size)
        ]

        result = repository.add_all(records)

        assert len(result) == batch_size

        assert (
            repository.count()
            == initial_count + batch_size
        )

        assert len({
            user.id for user in result
        }) == batch_size

    def test_empty_batch_rejected(
        self, repository
    ):
        with pytest.raises(
            ValueError,
            match="Batch must contain",
        ):
            repository.add_all([])

    def test_oversized_batch_rejected(
        self, repository
    ):
        records = [
            make_user_data()
            for _ in range(1001)
        ]

        with pytest.raises(
            ValueError,
            match="Batch must contain",
        ):
            repository.add_all(records)

    def test_bulk_defaults(
        self, repository
    ):
        users = repository.add_all([
            make_user_data()
            for _ in range(3)
        ])

        for user in users:

            assert user.id is not None
            assert user.is_active is True
            assert user.is_superuser is False
            assert user.created_at is not None
            assert user.updated_at is not None

    def test_bulk_instances_are_persistent(
        self, repository
    ):
        users = repository.add_all([
            make_user_data()
            for _ in range(3)
        ])

        for user in users:

            assert inspect(user).persistent

            assert (
                inspect(user).session
                is repository.session
            )

    def test_bulk_preserves_input_order(
        self, repository
    ):
        records = [
            make_user_data(full_name="Charlie"),
            make_user_data(full_name="Alice"),
            make_user_data(full_name="Bob"),
        ]

        result = repository.add_all(records)

        assert [
            user.full_name for user in result
        ] == [
            "Charlie",
            "Alice",
            "Bob",
        ]

    def test_bulk_does_not_modify_input(
        self, repository
    ):
        records = [
            make_user_data()
            for _ in range(3)
        ]

        original = [
            record.copy()
            for record in records
        ]

        repository.add_all(records)

        assert records == original

    def test_bulk_rejects_unknown_fields(
        self, repository
    ):
        initial_count = repository.count()

        records = [
            make_user_data(),
            make_user_data(
                unknown_field="invalid"
            ),
        ]

        with pytest.raises(
            ValueError,
            match="Unknown model fields",
        ):
            repository.add_all(records)

        assert repository.count() == initial_count
        assert len(repository.session.new) == 0

    def test_bulk_duplicate_email_atomicity(
        self, repository
    ):
        initial_count = repository.count()

        email = f"{uuid4().hex}@example.com"

        records = [
            make_user_data(email=email),
            make_user_data(email=email),
        ]

        with pytest.raises(IntegrityError):

            with repository.session.begin_nested():

                repository.add_all(records)

        assert repository.count() == initial_count
        assert repository.session.is_active

    def test_bulk_rollback(
        self, repository
    ):
        initial_count = repository.count()

        transaction = (
            repository.session.begin_nested()
        )

        repository.add_all([
            make_user_data()
            for _ in range(5)
        ])

        assert (
            repository.count()
            == initial_count + 5
        )

        transaction.rollback()

        assert repository.count() == initial_count

    def test_bulk_does_not_end_transaction(
        self, repository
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

            repository.add_all([
                make_user_data(),
                make_user_data(),
            ])

            commit.assert_not_called()
            rollback.assert_not_called()


# ============================================================
# PageResult metadata
# ============================================================


class TestPageResult:

    @pytest.mark.parametrize(
        "total,limit,expected",
        [
            (0, 20, 0),
            (1, 20, 1),
            (20, 20, 1),
            (21, 20, 2),
            (100, 20, 5),
            (101, 20, 6),
            (250, 20, 13),
            (1000, 100, 10),
        ],
    )
    def test_total_pages(
        self, total, limit, expected
    ):
        page = PageResult(
            items=[],
            total=total,
            limit=limit,
            offset=0,
        )

        assert page.total_pages == expected

    @pytest.mark.parametrize(
        "total,limit,offset,expected",
        [
            (0, 20, 0, False),
            (20, 20, 0, False),
            (21, 20, 0, True),
            (100, 20, 60, True),
            (100, 20, 80, False),
            (100, 20, 100, False),
        ],
    )
    def test_has_next(
        self, total, limit, offset, expected
    ):
        page = PageResult(
            items=[],
            total=total,
            limit=limit,
            offset=offset,
        )

        assert page.has_next is expected

    @pytest.mark.parametrize(
        "total,offset,expected",
        [
            (0, 0, False),
            (0, 20, False),
            (100, 0, False),
            (100, 20, True),
            (100, 200, True),
        ],
    )
    def test_has_previous(
        self, total, offset, expected
    ):
        page = PageResult(
            items=[],
            total=total,
            limit=20,
            offset=offset,
        )

        assert page.has_previous is expected
