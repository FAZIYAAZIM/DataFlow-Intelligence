"""Integration tests for DataSourceRepository."""

from unittest.mock import patch
from uuid import uuid4

import pytest

from app.models.data_source import DataSource
from app.repositories import (
    BaseRepository,
    DataSourceRepository,
    PageResult,
    UserRepository,
)


SOURCE_TYPES = [
    "rest_api",
    "database",
    "csv",
    "json",
    "webhook",
    "stream",
    "manual",
]


@pytest.fixture
def repository(db_session):
    return DataSourceRepository(db_session)


@pytest.fixture
def owners(db_session):
    users = UserRepository(db_session)

    return [
        users.create({
            "full_name": f"Test Owner {index}",
            "email": f"{uuid4().hex}@example.com",
            "hashed_password": "test-only-hash",
        })
        for index in range(2)
    ]


def create_source(
    repository,
    owner,
    name="Test Source",
    source_type="manual",
    is_active=True,
    description=None,
):
    return repository.create({
        "user_id": owner.id,
        "name": name,
        "source_type": source_type,
        "is_active": is_active,
        "description": description,
        "configuration": {"mode": "test"},
    })


@pytest.fixture
def sources(repository, owners):
    first, second = owners

    return [
        create_source(
            repository, first, "Alpha API",
            "rest_api", True, "Weather information",
        ),
        create_source(
            repository, first, "Beta CSV",
            "csv", False, "Historical data",
        ),
        create_source(
            repository, first, "Gamma API",
            "rest_api", True,
        ),
        create_source(
            repository, first, "Delta JSON",
            "json", False,
        ),
        create_source(
            repository, first, "Epsilon Manual",
            "manual", True,
        ),
        create_source(
            repository, second, "Alpha API",
            "rest_api", True, "Weather information",
        ),
    ]


class TestArchitecture:

    def test_inheritance(self):
        assert issubclass(
            DataSourceRepository,
            BaseRepository,
        )

    def test_model(self, repository):
        assert repository.model is DataSource

    def test_update_allowlist(self):
        assert repository_fields() == {
            "name", "description",
        }

    def test_sort_allowlist(self):
        assert DataSourceRepository.sortable_fields == {
            "id", "name", "source_type",
            "is_active", "created_at", "updated_at",
        }

    @pytest.mark.parametrize("source_type", SOURCE_TYPES)
    def test_supported_source_types(
        self, repository, owners, source_type
    ):
        source = create_source(
            repository,
            owners[0],
            source_type=source_type,
        )

        result = repository.list_sources(
            owners[0].id,
            source_type=source_type,
        )

        assert result.items == [source]


def repository_fields():
    return DataSourceRepository.updatable_fields


class TestOwnership:

    def test_owned_lookup(
        self, repository, owners, sources
    ):
        assert repository.get_owned_by_id(
            sources[0].id,
            owners[0].id,
        ) is sources[0]

    def test_cross_owner_lookup(
        self, repository, owners, sources
    ):
        assert repository.get_owned_by_id(
            sources[5].id,
            owners[0].id,
        ) is None

    def test_missing_lookup(
        self, repository, owners
    ):
        assert repository.get_owned_by_id(
            uuid4(),
            owners[0].id,
        ) is None

    def test_active_lookup(
        self, repository, owners, sources
    ):
        assert repository.get_active_owned_by_id(
            sources[0].id,
            owners[0].id,
        ) is sources[0]

    def test_inactive_lookup(
        self, repository, owners, sources
    ):
        assert repository.get_active_owned_by_id(
            sources[1].id,
            owners[0].id,
        ) is None

    def test_cross_owner_active_lookup(
        self, repository, owners, sources
    ):
        assert repository.get_active_owned_by_id(
            sources[5].id,
            owners[0].id,
        ) is None

    def test_owned_exists(
        self, repository, owners, sources
    ):
        assert repository.source_exists(
            sources[0].id,
            owners[0].id,
        )

    def test_cross_owner_exists(
        self, repository, owners, sources
    ):
        assert not repository.source_exists(
            sources[5].id,
            owners[0].id,
        )

    def test_missing_exists(
        self, repository, owners
    ):
        assert not repository.source_exists(
            uuid4(),
            owners[0].id,
        )

    @pytest.mark.parametrize("owner", [
        None, "", 123, True, [],
    ])
    def test_invalid_owner(
        self, repository, owner
    ):
        with pytest.raises(ValueError):
            repository.list_sources(owner)


class TestFiltering:

    @pytest.mark.parametrize(
        "source_type,is_active,expected",
        [
            (None, None, 5),
            (None, True, 3),
            (None, False, 2),
            ("rest_api", None, 2),
            ("rest_api", True, 2),
            ("rest_api", False, 0),
            ("csv", False, 1),
            ("json", False, 1),
            ("manual", True, 1),
            ("database", None, 0),
            ("webhook", None, 0),
            ("stream", None, 0),
        ],
    )
    def test_combined_filters(
        self,
        repository,
        owners,
        sources,
        source_type,
        is_active,
        expected,
    ):
        result = repository.list_sources(
            owners[0].id,
            source_type=source_type,
            is_active=is_active,
        )

        assert isinstance(result, PageResult)
        assert result.total == expected
        assert len(result.items) == expected

        assert all(
            source.user_id == owners[0].id
            for source in result.items
        )

        for source in result.items:
            if source_type is not None:
                assert source.source_type == source_type

            if is_active is not None:
                assert source.is_active is is_active

    def test_second_owner_isolated(
        self, repository, owners, sources
    ):
        result = repository.list_sources(
            owners[1].id
        )

        assert result.items == [sources[5]]
        assert result.total == 1

    def test_unknown_owner_empty(
        self, repository
    ):
        result = repository.list_sources(uuid4())

        assert result.items == []
        assert result.total == 0

    @pytest.mark.parametrize("value", [
        "", "unknown", "REST_API", 123, True, [],
    ])
    def test_invalid_source_type(
        self, repository, owners, value
    ):
        with pytest.raises(ValueError):
            repository.list_sources(
                owners[0].id,
                source_type=value,
            )

    @pytest.mark.parametrize("value", [
        0, 1, "true", "false", [], {},
    ])
    def test_invalid_active_filter(
        self, repository, owners, value
    ):
        with pytest.raises(ValueError):
            repository.list_sources(
                owners[0].id,
                is_active=value,
            )


class TestSearch:

    @pytest.mark.parametrize(
        "search,expected",
        [
            ("API", 2),
            ("api", 2),
            ("  API  ", 2),
            ("Alpha", 1),
            ("Weather", 1),
            ("Historical", 1),
            ("CSV", 1),
            ("nonexistent", 0),
        ],
    )
    def test_search(
        self,
        repository,
        owners,
        sources,
        search,
        expected,
    ):
        result = repository.search_sources(
            owners[0].id,
            search,
        )

        assert result.total == expected

        assert all(
            source.user_id == owners[0].id
            for source in result.items
        )

    @pytest.mark.parametrize("character", [
        "%", "_", "/",
    ])
    def test_literal_wildcards(
        self, repository, owners, character
    ):
        target = create_source(
            repository,
            owners[0],
            f"Literal{character}Value",
        )

        create_source(
            repository,
            owners[0],
            "LiteralXValue",
        )

        result = repository.search_sources(
            owners[0].id,
            f"Literal{character}Value",
        )

        assert result.items == [target]

    def test_parameterized_search(
        self, repository, owners
    ):
        value = "' OR 1=1 --"

        target = create_source(
            repository,
            owners[0],
            value,
        )

        result = repository.search_sources(
            owners[0].id,
            value,
        )

        assert result.items == [target]

    @pytest.mark.parametrize("value", [
        "", " ", "\t\n", "x" * 151,
        None, 123, True, [], {},
        "invalid\x00text", "\ud800",
    ])
    def test_invalid_search(
        self, repository, owners, value
    ):
        with pytest.raises(ValueError):
            repository.search_sources(
                owners[0].id,
                value,
            )

    def test_search_with_filters(
        self, repository, owners, sources
    ):
        result = repository.search_sources(
            owners[0].id,
            "API",
            source_type="rest_api",
            is_active=True,
        )

        assert result.total == 2


class TestCount:

    @pytest.mark.parametrize(
        "source_type,is_active,expected",
        [
            (None, None, 5),
            (None, True, 3),
            (None, False, 2),
            ("rest_api", None, 2),
            ("csv", False, 1),
            ("csv", True, 0),
        ],
    )
    def test_filtered_count(
        self,
        repository,
        owners,
        sources,
        source_type,
        is_active,
        expected,
    ):
        assert repository.count_sources(
            owners[0].id,
            source_type=source_type,
            is_active=is_active,
        ) == expected

    def test_search_count(
        self, repository, owners, sources
    ):
        assert repository.count_sources(
            owners[0].id,
            search="API",
        ) == 2

    def test_unknown_owner_count(
        self, repository
    ):
        assert repository.count_sources(
            uuid4()
        ) == 0


class TestSorting:

    @pytest.mark.parametrize("field", [
        "id", "name", "source_type",
        "is_active", "created_at", "updated_at",
    ])
    @pytest.mark.parametrize("order", [
        "asc", "desc",
    ])
    def test_supported_sorting(
        self,
        repository,
        owners,
        sources,
        field,
        order,
    ):
        result = repository.list_sources(
            owners[0].id,
            sort_by=field,
            sort_order=order,
        )

        values = [
            getattr(source, field)
            for source in result.items
        ]

        assert len(values) == 5

        assert values == sorted(
            values,
            reverse=(order == "desc"),
        )

    @pytest.mark.parametrize("field", [
        "configuration", "user_id",
        "unknown_field", "__dict__",
        "name DESC", "",
    ])
    def test_invalid_sort_field(
        self, repository, owners, field
    ):
        with pytest.raises(ValueError):
            repository.list_sources(
                owners[0].id,
                sort_by=field,
            )

    @pytest.mark.parametrize("order", [
        "ASC", "DESC", "", None, 1,
    ])
    def test_invalid_sort_order(
        self, repository, owners, order
    ):
        with pytest.raises(ValueError):
            repository.list_sources(
                owners[0].id,
                sort_order=order,
            )

    @pytest.mark.parametrize("order", [
        "asc", "desc",
    ])
    def test_deterministic_ties(
        self,
        repository,
        owners,
        sources,
        order,
    ):
        result = repository.list_sources(
            owners[0].id,
            sort_by="is_active",
            sort_order=order,
        )

        for active in (True, False):
            ids = [
                source.id
                for source in result.items
                if source.is_active is active
            ]

            assert ids == sorted(ids)


class TestPagination:

    @pytest.mark.parametrize(
        "limit,offset,size,next_page,previous",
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
    def test_page(
        self,
        repository,
        owners,
        sources,
        limit,
        offset,
        size,
        next_page,
        previous,
    ):
        result = repository.list_sources(
            owners[0].id,
            limit=limit,
            offset=offset,
        )

        assert result.total == 5
        assert len(result.items) == size
        assert result.has_next is next_page
        assert result.has_previous is previous
        assert result.limit == limit
        assert result.offset == offset

    @pytest.mark.parametrize("limit", [
        0, -1, 101, True, 1.5, "10", None,
    ])
    def test_invalid_limit(
        self, repository, owners, limit
    ):
        with pytest.raises(ValueError):
            repository.list_sources(
                owners[0].id,
                limit=limit,
            )

    @pytest.mark.parametrize("offset", [
        -1, 2147483648, True, 1.5, "10", None,
    ])
    def test_invalid_offset(
        self, repository, owners, offset
    ):
        with pytest.raises(ValueError):
            repository.list_sources(
                owners[0].id,
                offset=offset,
            )

    def test_no_page_overlap(
        self, repository, owners, sources
    ):
        first = repository.list_sources(
            owners[0].id,
            limit=2,
            offset=0,
        )

        second = repository.list_sources(
            owners[0].id,
            limit=2,
            offset=2,
        )

        assert {
            source.id for source in first.items
        }.isdisjoint({
            source.id for source in second.items
        })


class TestMutations:

    def test_activate(
        self, repository, owners, sources
    ):
        result = repository.activate(
            sources[1].id,
            owners[0].id,
        )

        assert result.is_active is True

    def test_deactivate(
        self, repository, owners, sources
    ):
        result = repository.deactivate(
            sources[0].id,
            owners[0].id,
        )

        assert result.is_active is False

    def test_activate_already_active(
        self, repository, owners, sources
    ):
        assert repository.activate(
            sources[0].id,
            owners[0].id,
        ).is_active is True

    def test_deactivate_already_inactive(
        self, repository, owners, sources
    ):
        assert repository.deactivate(
            sources[1].id,
            owners[0].id,
        ).is_active is False

    def test_update_name(
        self, repository, owners, sources
    ):
        result = repository.update_owned(
            sources[0].id,
            owners[0].id,
            {"name": "Updated Source"},
        )

        assert result.name == "Updated Source"

    def test_clear_description(
        self, repository, owners, sources
    ):
        result = repository.update_owned(
            sources[0].id,
            owners[0].id,
            {"description": None},
        )

        assert result.description is None

    def test_empty_update(
        self, repository, owners, sources
    ):
        with pytest.raises(ValueError):
            repository.update_owned(
                sources[0].id,
                owners[0].id,
                {},
            )

    @pytest.mark.parametrize("field", [
        "id", "user_id", "source_type",
        "configuration", "is_active",
        "created_at", "updated_at",
        "unknown_field",
    ])
    def test_protected_fields(
        self, repository, owners, sources, field
    ):
        with pytest.raises(ValueError):
            repository.update_owned(
                sources[0].id,
                owners[0].id,
                {field: "forbidden"},
            )

    def test_delete_owned(
        self, repository, owners, sources
    ):
        source_id = sources[0].id

        repository.delete_owned(
            source_id,
            owners[0].id,
        )

        assert repository.get_owned_by_id(
            source_id,
            owners[0].id,
        ) is None

        assert repository.count_sources(
            owners[0].id
        ) == 4

    @pytest.mark.parametrize("method,extra", [
        ("activate", ()),
        ("deactivate", ()),
        ("update_owned", ({"name": "Forbidden"},)),
        ("update_configuration", ({"mode": "new"},)),
        ("delete_owned", ()),
    ])
    @pytest.mark.parametrize("missing", [
        False, True,
    ])
    def test_unauthorized_or_missing_mutation(
        self,
        repository,
        owners,
        sources,
        method,
        extra,
        missing,
    ):
        target = sources[5]

        source_id = (
            uuid4() if missing else target.id
        )

        with pytest.raises(LookupError):
            getattr(repository, method)(
                source_id,
                owners[0].id,
                *extra,
            )

        assert target.name == "Alpha API"
        assert target.is_active is True
        assert target.configuration == {
            "mode": "test"
        }

        assert repository.source_exists(
            target.id,
            owners[1].id,
        )


class TestConfiguration:

    def test_replace_configuration(
        self, repository, owners, sources
    ):
        result = repository.update_configuration(
            sources[0].id,
            owners[0].id,
            {"format": "json", "options": {"enabled": True}},
        )

        assert result.configuration == {
            "format": "json",
            "options": {"enabled": True},
        }

    def test_clear_configuration(
        self, repository, owners, sources
    ):
        result = repository.update_configuration(
            sources[0].id,
            owners[0].id,
            {},
        )

        assert result.configuration == {}

    def test_nested_input_not_shared(
        self, repository, owners, sources
    ):
        configuration = {
            "options": {"enabled": True}
        }

        result = repository.update_configuration(
            sources[0].id,
            owners[0].id,
            configuration,
        )

        configuration["options"]["enabled"] = False

        assert result.configuration[
            "options"
        ]["enabled"] is True

    @pytest.mark.parametrize("configuration", [
        None,
        [],
        "invalid",
        123,
        True,
        {"value": float("nan")},
        {"value": float("inf")},
        {"value": float("-inf")},
        {"value": "invalid\x00text"},
        {"value": "\ud800"},
        {"invalid\x00key": "value"},
        {123: "invalid key"},
        {"value": object()},
    ])
    def test_invalid_configuration(
        self,
        repository,
        owners,
        sources,
        configuration,
    ):
        with pytest.raises(ValueError):
            repository.update_configuration(
                sources[0].id,
                owners[0].id,
                configuration,
            )

        assert sources[0].configuration == {
            "mode": "test"
        }

    def test_configuration_preserves_owner(
        self, repository, owners, sources
    ):
        result = repository.update_configuration(
            sources[0].id,
            owners[0].id,
            {"mode": "updated"},
        )

        assert result.user_id == owners[0].id
        assert result.source_type == "rest_api"


class TestTransactions:

    @pytest.mark.parametrize("method,extra", [
        ("activate", ()),
        ("deactivate", ()),
        ("update_owned", ({"name": "Updated"},)),
        ("update_configuration", ({"mode": "updated"},)),
        ("delete_owned", ()),
    ])
    def test_no_internal_transaction_control(
        self,
        repository,
        owners,
        sources,
        db_session,
        method,
        extra,
    ):
        with (
            patch.object(db_session, "commit") as commit,
            patch.object(db_session, "rollback") as rollback,
        ):
            getattr(repository, method)(
                sources[0].id,
                owners[0].id,
                *extra,
            )

            commit.assert_not_called()
            rollback.assert_not_called()

    def test_deactivation_rollback(
        self, repository, owners, sources, db_session
    ):
        transaction = db_session.begin_nested()

        repository.deactivate(
            sources[0].id,
            owners[0].id,
        )

        assert sources[0].is_active is False

        transaction.rollback()

        assert sources[0].is_active is True

    def test_configuration_rollback(
        self, repository, owners, sources, db_session
    ):
        transaction = db_session.begin_nested()

        repository.update_configuration(
            sources[0].id,
            owners[0].id,
            {"mode": "temporary"},
        )

        transaction.rollback()

        assert sources[0].configuration == {
            "mode": "test"
        }

    def test_delete_rollback(
        self, repository, owners, sources, db_session
    ):
        source_id = sources[0].id

        transaction = db_session.begin_nested()

        repository.delete_owned(
            source_id,
            owners[0].id,
        )

        assert not repository.source_exists(
            source_id,
            owners[0].id,
        )

        transaction.rollback()

        assert repository.source_exists(
            source_id,
            owners[0].id,
        )

    def test_multiple_changes_rollback(
        self, repository, owners, sources, db_session
    ):
        transaction = db_session.begin_nested()

        repository.deactivate(
            sources[0].id,
            owners[0].id,
        )

        repository.update_owned(
            sources[0].id,
            owners[0].id,
            {"name": "Temporary"},
        )

        repository.update_configuration(
            sources[0].id,
            owners[0].id,
            {"mode": "temporary"},
        )

        transaction.rollback()

        assert sources[0].name == "Alpha API"
        assert sources[0].is_active is True
        assert sources[0].configuration == {
            "mode": "test"
        }
