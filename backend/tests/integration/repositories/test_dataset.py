"""Integration tests for DatasetRepository."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.dataset import Dataset
from app.repositories import (
    BaseRepository,
    DataSourceRepository,
    DatasetRepository,
    PageResult,
    UserRepository,
)


MAX_BIGINT = 9223372036854775807


@pytest.fixture
def repository(db_session):
    return DatasetRepository(db_session)


@pytest.fixture
def owners(db_session):

    repository = UserRepository(db_session)

    return [
        repository.create({
            "full_name": f"Owner {index}",
            "email": f"{uuid4().hex}@example.com",
            "hashed_password": "test-only-hash",
        })
        for index in range(2)
    ]


@pytest.fixture
def sources(db_session, owners):

    repository = DataSourceRepository(db_session)

    return [
        repository.create({
            "user_id": owner.id,
            "name": f"Source {index}",
            "source_type": "manual",
            "configuration": {},
        })
        for index, owner in enumerate([
            owners[0],
            owners[0],
            owners[1],
        ])
    ]


@pytest.fixture
def datasets(repository, owners, sources):

    definitions = [
        (0, 0, "Alpha", 0, True),
        (0, 0, "Beta", 10, False),
        (0, 1, "Gamma", 20, True),
        (0, 1, "Delta", 30, False),
        (0, 1, "Epsilon", 40, True),
        (1, 2, "Alpha", 100, True),
    ]

    results = []

    for owner, source, name, count, active in definitions:

        dataset = repository.create_owned(
            owners[owner].id,
            sources[source].id,
            {
                "name": name,
                "description": f"{name} information",
                "is_active": active,
            },
        )

        if count:
            repository.increment_record_count(
                dataset.id,
                owners[owner].id,
                count,
            )

        results.append(dataset)

    return results


class TestArchitecture:

    def test_inheritance(self):
        assert issubclass(
            DatasetRepository, BaseRepository
        )

    def test_model(self, repository):
        assert repository.model is Dataset

    def test_update_policy(self):
        assert DatasetRepository.updatable_fields == {
            "name", "description"
        }

    def test_sort_policy(self):
        assert DatasetRepository.sortable_fields == {
            "id", "name", "record_count", "is_active",
            "last_ingested_at", "created_at", "updated_at",
        }


class TestOwnership:

    def test_owned_lookup(
        self, repository, owners, datasets
    ):
        assert repository.get_owned_by_id(
            datasets[0].id, owners[0].id
        ) is datasets[0]

    def test_cross_owner_lookup(
        self, repository, owners, datasets
    ):
        assert repository.get_owned_by_id(
            datasets[5].id, owners[0].id
        ) is None

    def test_missing_lookup(
        self, repository, owners
    ):
        assert repository.get_owned_by_id(
            uuid4(), owners[0].id
        ) is None

    @pytest.mark.parametrize(
        "index,expected",
        [(0, True), (1, False), (5, False)],
    )
    def test_active_lookup(
        self, repository, owners, datasets,
        index, expected,
    ):
        result = repository.get_active_owned_by_id(
            datasets[index].id,
            owners[0].id,
        )

        assert (result is not None) is expected

    @pytest.mark.parametrize(
        "index,expected",
        [(0, True), (4, True), (5, False)],
    )
    def test_exists(
        self, repository, owners, datasets,
        index, expected,
    ):
        assert repository.dataset_exists(
            datasets[index].id,
            owners[0].id,
        ) is expected

    @pytest.mark.parametrize("owner", [
        None, "", 123, True, [],
    ])
    def test_invalid_owner(
        self, repository, owner
    ):
        with pytest.raises(ValueError):
            repository.list_datasets(owner)


class TestCreation:

    def test_create_owned(
        self, repository, owners, sources
    ):
        result = repository.create_owned(
            owners[0].id,
            sources[0].id,
            {"name": "  New Dataset  "},
        )

        assert result.name == "New Dataset"
        assert result.data_source_id == sources[0].id
        assert result.record_count == 0

    def test_cross_owner_creation(
        self, repository, owners, sources
    ):
        with pytest.raises(LookupError):
            repository.create_owned(
                owners[0].id,
                sources[2].id,
                {"name": "Forbidden"},
            )

    def test_missing_source(
        self, repository, owners
    ):
        with pytest.raises(LookupError):
            repository.create_owned(
                owners[0].id,
                uuid4(),
                {"name": "Missing"},
            )

    @pytest.mark.parametrize("field", [
        "id", "data_source_id", "record_count",
        "last_ingested_at", "created_at",
        "updated_at", "unknown_field",
    ])
    def test_protected_creation_fields(
        self, repository, owners, sources, field
    ):
        with pytest.raises(ValueError):
            repository.create_owned(
                owners[0].id,
                sources[0].id,
                {"name": "Test", field: 100},
            )

    @pytest.mark.parametrize("name", [
        "", " ", None, 123,
        "x" * 151, "bad\x00name", "\ud800",
    ])
    def test_invalid_name(
        self, repository, owners, sources, name
    ):
        with pytest.raises(ValueError):
            repository.create_owned(
                owners[0].id,
                sources[0].id,
                {"name": name},
            )

    def test_duplicate_name(
        self, repository, owners, sources,
        datasets, db_session,
    ):
        with pytest.raises(IntegrityError):
            with db_session.begin_nested():
                repository.create_owned(
                    owners[0].id,
                    sources[0].id,
                    {"name": "Alpha"},
                )

    def test_same_name_different_source(
        self, repository, owners, sources, datasets
    ):
        result = repository.create_owned(
            owners[0].id,
            sources[1].id,
            {"name": "Alpha"},
        )

        assert result.name == "Alpha"

    def test_name_exists(
        self, repository, owners, sources, datasets
    ):
        assert repository.name_exists(
            owners[0].id,
            sources[0].id,
            "Alpha",
        )

    def test_name_exclusion(
        self, repository, owners, sources, datasets
    ):
        assert not repository.name_exists(
            owners[0].id,
            sources[0].id,
            "Alpha",
            exclude_dataset_id=datasets[0].id,
        )

    def test_cross_owner_name_check(
        self, repository, owners, sources, datasets
    ):
        assert not repository.name_exists(
            owners[0].id,
            sources[2].id,
            "Alpha",
        )


class TestFiltering:

    @pytest.mark.parametrize(
        "filters,expected",
        [
            ({}, 5),
            ({"is_active": True}, 3),
            ({"is_active": False}, 2),
            ({"min_record_count": 20}, 3),
            ({"max_record_count": 20}, 3),
            ({"min_record_count": 10,
              "max_record_count": 30}, 3),
            ({"min_record_count": 100}, 0),
            ({"max_record_count": 0}, 1),
            ({"is_active": True,
              "min_record_count": 20}, 2),
            ({"search": "Alpha"}, 1),
            ({"search": "information"}, 5),
        ],
    )
    def test_filters(
        self, repository, owners, datasets,
        filters, expected,
    ):
        result = repository.list_datasets(
            owners[0].id,
            **filters,
        )

        assert isinstance(result, PageResult)
        assert result.total == expected
        assert len(result.items) == expected

        assert datasets[5] not in result.items

        assert repository.count_datasets(
            owners[0].id,
            **filters,
        ) == expected

    @pytest.mark.parametrize(
        "index,expected",
        [(0, 2), (1, 3), (2, 0)],
    )
    def test_source_filter(
        self, repository, owners, sources,
        datasets, index, expected,
    ):
        result = repository.list_datasets(
            owners[0].id,
            data_source_id=sources[index].id,
        )

        assert result.total == expected

    @pytest.mark.parametrize("filters", [
        {"min_record_count": -1},
        {"max_record_count": MAX_BIGINT + 1},
        {"min_record_count": True},
        {"min_record_count": 1.5},
        {"max_record_count": "10"},
        {"min_record_count": 20,
         "max_record_count": 10},
        {"is_active": 1},
        {"is_active": "true"},
        {"data_source_id": "invalid"},
    ])
    def test_invalid_filters(
        self, repository, owners, filters
    ):
        with pytest.raises(ValueError):
            repository.list_datasets(
                owners[0].id,
                **filters,
            )


class TestSearch:

    @pytest.mark.parametrize(
        "search,expected",
        [
            ("alpha", 1),
            ("ALPHA", 1),
            ("  Alpha  ", 1),
            ("information", 5),
            ("nonexistent", 0),
        ],
    )
    def test_search(
        self, repository, owners, datasets,
        search, expected,
    ):
        result = repository.search_datasets(
            owners[0].id,
            search,
        )

        assert result.total == expected

    @pytest.mark.parametrize("value", [
        "", " ", None, 123, True,
        [], {}, "x" * 151,
        "bad\x00text", "\ud800",
    ])
    def test_invalid_search(
        self, repository, owners, value
    ):
        with pytest.raises(ValueError):
            repository.search_datasets(
                owners[0].id,
                value,
            )

    @pytest.mark.parametrize("character", [
        "%", "_", "/",
    ])
    def test_literal_search(
        self, repository, owners, sources,
        character,
    ):
        target = repository.create_owned(
            owners[0].id,
            sources[0].id,
            {"name": f"Literal{character}Value"},
        )

        repository.create_owned(
            owners[0].id,
            sources[0].id,
            {"name": "LiteralXValue"},
        )

        result = repository.search_datasets(
            owners[0].id,
            f"Literal{character}Value",
        )

        assert result.items == [target]


class TestSorting:

    @pytest.mark.parametrize("field", [
        "id", "name", "record_count",
        "is_active", "last_ingested_at",
        "created_at", "updated_at",
    ])
    @pytest.mark.parametrize("order", [
        "asc", "desc",
    ])
    def test_sorting(
        self, repository, owners, datasets,
        field, order,
    ):
        result = repository.list_datasets(
            owners[0].id,
            sort_by=field,
            sort_order=order,
        )

        values = [
            getattr(dataset, field)
            for dataset in result.items
        ]

        nonnull = [
            value for value in values
            if value is not None
        ]

        assert nonnull == sorted(
            nonnull,
            reverse=(order == "desc"),
        )

        assert values == (
            nonnull
            + [None] * values.count(None)
        )

    @pytest.mark.parametrize("field", [
        "schema_definition", "metadata_info",
        "data_source_id", "__dict__", "",
    ])
    def test_invalid_sorting(
        self, repository, owners, field
    ):
        with pytest.raises(ValueError):
            repository.list_datasets(
                owners[0].id,
                sort_by=field,
            )


class TestPagination:

    @pytest.mark.parametrize(
        "limit,offset,expected",
        [
            (2, 0, 2),
            (2, 2, 2),
            (2, 4, 1),
            (2, 5, 0),
            (100, 0, 5),
        ],
    )
    def test_pagination(
        self, repository, owners, datasets,
        limit, offset, expected,
    ):
        result = repository.list_datasets(
            owners[0].id,
            limit=limit,
            offset=offset,
        )

        assert result.total == 5
        assert len(result.items) == expected
        assert result.limit == limit
        assert result.offset == offset

    @pytest.mark.parametrize("options", [
        {"limit": 0},
        {"limit": 101},
        {"limit": True},
        {"offset": -1},
        {"offset": 2147483648},
        {"sort_order": "ASC"},
    ])
    def test_invalid_options(
        self, repository, owners, options
    ):
        with pytest.raises(ValueError):
            repository.list_datasets(
                owners[0].id,
                **options,
            )


class TestMutations:

    def test_activate(
        self, repository, owners, datasets
    ):
        assert repository.activate(
            datasets[1].id,
            owners[0].id,
        ).is_active is True

    def test_deactivate(
        self, repository, owners, datasets
    ):
        assert repository.deactivate(
            datasets[0].id,
            owners[0].id,
        ).is_active is False

    def test_update(
        self, repository, owners, datasets
    ):
        result = repository.update_owned(
            datasets[0].id,
            owners[0].id,
            {"name": "Updated", "description": None},
        )

        assert result.name == "Updated"
        assert result.description is None

    @pytest.mark.parametrize("field", [
        "id", "data_source_id", "record_count",
        "schema_definition", "metadata_info",
        "is_active", "last_ingested_at",
        "created_at", "updated_at",
    ])
    def test_protected_update(
        self, repository, owners, datasets, field
    ):
        with pytest.raises(ValueError):
            repository.update_owned(
                datasets[0].id,
                owners[0].id,
                {field: "forbidden"},
            )

    @pytest.mark.parametrize("method,extra", [
        ("activate", ()),
        ("deactivate", ()),
        ("update_owned", ({"name": "Forbidden"},)),
        ("update_schema", ({"fields": []},)),
        ("update_metadata", ({"version": 1},)),
        ("increment_record_count", (10,)),
        ("delete_owned", ()),
    ])
    def test_cross_owner_mutation(
        self, repository, owners, datasets,
        method, extra,
    ):
        target = datasets[5]

        with pytest.raises(LookupError):
            getattr(repository, method)(
                target.id,
                owners[0].id,
                *extra,
            )

        assert target.name == "Alpha"
        assert target.record_count == 100
        assert target.is_active is True

        assert repository.dataset_exists(
            target.id,
            owners[1].id,
        )

    def test_delete(
        self, repository, owners, datasets
    ):
        dataset_id = datasets[0].id

        repository.delete_owned(
            dataset_id,
            owners[0].id,
        )

        assert not repository.dataset_exists(
            dataset_id,
            owners[0].id,
        )


class TestJsonManagement:

    @pytest.mark.parametrize("method,field", [
        ("update_schema", "schema_definition"),
        ("update_metadata", "metadata_info"),
    ])
    def test_json_update(
        self, repository, owners, datasets,
        method, field,
    ):
        value = {"fields": [{"name": "temperature"}]}

        result = getattr(repository, method)(
            datasets[0].id,
            owners[0].id,
            value,
        )

        assert getattr(result, field) == value

    @pytest.mark.parametrize("method", [
        "update_schema",
        "update_metadata",
    ])
    @pytest.mark.parametrize("value", [
        None, [], True, "invalid",
        {"value": float("nan")},
        {"value": float("inf")},
        {"value": "bad\x00text"},
        {"value": "\ud800"},
        {123: "invalid key"},
        {"value": object()},
    ])
    def test_invalid_json(
        self, repository, owners, datasets,
        method, value,
    ):
        with pytest.raises(ValueError):
            getattr(repository, method)(
                datasets[0].id,
                owners[0].id,
                value,
            )


class TestRecordCount:

    def test_increment(
        self, repository, owners, datasets
    ):
        result = repository.increment_record_count(
            datasets[0].id,
            owners[0].id,
            5,
        )

        assert result.record_count == 5
        assert result.last_ingested_at is not None

    def test_multiple_increments(
        self, repository, owners, datasets
    ):
        for amount in (5, 10, 20):
            repository.increment_record_count(
                datasets[0].id,
                owners[0].id,
                amount,
            )

        assert datasets[0].record_count == 35

    def test_timestamp_does_not_regress(
        self, repository, owners, datasets
    ):
        now = datetime.now(timezone.utc)

        repository.increment_record_count(
            datasets[0].id,
            owners[0].id,
            1,
            ingested_at=now,
        )

        repository.increment_record_count(
            datasets[0].id,
            owners[0].id,
            1,
            ingested_at=now - timedelta(days=1),
        )

        assert datasets[0].last_ingested_at == now
        assert datasets[0].record_count == 2

    @pytest.mark.parametrize("amount", [
        0, -1, True, 1.5, "10",
        None, MAX_BIGINT + 1,
    ])
    def test_invalid_increment(
        self, repository, owners, datasets,
        amount,
    ):
        with pytest.raises(ValueError):
            repository.increment_record_count(
                datasets[0].id,
                owners[0].id,
                amount,
            )

    def test_naive_timestamp(
        self, repository, owners, datasets
    ):
        with pytest.raises(ValueError):
            repository.increment_record_count(
                datasets[0].id,
                owners[0].id,
                1,
                ingested_at=datetime(2027, 1, 1),
            )

    def test_overflow(
        self, repository, owners, datasets
    ):
        repository.increment_record_count(
            datasets[0].id,
            owners[0].id,
            MAX_BIGINT,
        )

        with pytest.raises(ValueError):
            repository.increment_record_count(
                datasets[0].id,
                owners[0].id,
                1,
            )

        assert datasets[0].record_count == MAX_BIGINT

    def test_increment_rollback(
        self, repository, owners, datasets,
        db_session,
    ):
        transaction = db_session.begin_nested()

        repository.increment_record_count(
            datasets[0].id,
            owners[0].id,
            100,
        )

        assert datasets[0].record_count == 100

        transaction.rollback()

        assert datasets[0].record_count == 0
        assert datasets[0].last_ingested_at is None


class TestTransactions:

    @pytest.mark.parametrize("method,extra", [
        ("activate", ()),
        ("deactivate", ()),
        ("update_owned", ({"name": "Updated"},)),
        ("update_schema", ({"fields": []},)),
        ("update_metadata", ({"version": 1},)),
        ("increment_record_count", (5,)),
        ("delete_owned", ()),
    ])
    def test_transaction_ownership(
        self, repository, owners, datasets,
        db_session, method, extra,
    ):
        with (
            patch.object(db_session, "commit") as commit,
            patch.object(db_session, "rollback") as rollback,
        ):
            getattr(repository, method)(
                datasets[0].id,
                owners[0].id,
                *extra,
            )

            commit.assert_not_called()
            rollback.assert_not_called()

    def test_multiple_changes_rollback(
        self, repository, owners, datasets,
        db_session,
    ):
        target = datasets[0]
        original_schema = target.schema_definition

        transaction = db_session.begin_nested()

        repository.deactivate(
            target.id, owners[0].id
        )

        repository.update_schema(
            target.id, owners[0].id,
            {"fields": ["temperature"]},
        )

        repository.increment_record_count(
            target.id, owners[0].id, 10
        )

        transaction.rollback()

        assert target.is_active is True
        assert target.record_count == 0
        assert target.schema_definition == original_schema

    def test_delete_rollback(
        self, repository, owners, datasets,
        db_session,
    ):
        dataset_id = datasets[0].id

        transaction = db_session.begin_nested()

        repository.delete_owned(
            dataset_id, owners[0].id
        )

        assert not repository.dataset_exists(
            dataset_id, owners[0].id
        )

        transaction.rollback()

        assert repository.dataset_exists(
            dataset_id, owners[0].id
        )
