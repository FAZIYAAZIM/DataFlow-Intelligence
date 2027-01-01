"""Integration tests for DataRecordRepository."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.models.data_record import DataRecord
from app.repositories import (
    BaseRepository,
    DataRecordRepository,
    DataSourceRepository,
    DatasetRepository,
    PageResult,
    RecordBatchResult,
    UserRepository,
)


MAX_BIGINT = 9223372036854775807


@pytest.fixture
def repository(db_session):
    return DataRecordRepository(db_session)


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
def datasets(db_session, owners):

    sources = DataSourceRepository(db_session)
    repository = DatasetRepository(db_session)

    results = []

    for owner in owners:

        source = sources.create({
            "user_id": owner.id,
            "name": "Test Source",
            "source_type": "manual",
            "configuration": {},
        })

        for index in range(2):

            results.append(
                repository.create_owned(
                    owner.id,
                    source.id,
                    {"name": f"Dataset {index}"},
                )
            )

    return results


@pytest.fixture
def records(repository, owners, datasets):

    now = datetime.now(timezone.utc)

    results = []

    for index in range(5):

        record = repository.insert_owned(
            owners[0].id,
            datasets[0].id,
            {
                "external_id": f"event-{index}",
                "payload": {"value": index},
                "idempotency_key": f"key-{index}",
                "event_timestamp": (
                    now + timedelta(seconds=index)
                ),
            },
        )

        if index == 1:

            repository.update_validation(
                record.id,
                owners[0].id,
                "valid",
            )

        if index == 2:

            repository.update_validation(
                record.id,
                owners[0].id,
                "invalid",
                [{"code": "INVALID_VALUE"}],
            )

        results.append(record)

    results.append(
        repository.insert_owned(
            owners[1].id,
            datasets[2].id,
            {
                "external_id": "event-0",
                "payload": {"value": 0},
                "idempotency_key": "key-0",
            },
        )
    )

    return results


class TestArchitecture:

    def test_inheritance(self):
        assert issubclass(
            DataRecordRepository,
            BaseRepository,
        )

    def test_model(self, repository):
        assert repository.model is DataRecord

    def test_immutable_payload_policy(self):
        assert DataRecordRepository.updatable_fields == set()

    def test_sort_policy(self):
        assert DataRecordRepository.sortable_fields == {
            "id",
            "external_id",
            "validation_status",
            "event_timestamp",
            "ingested_at",
            "created_at",
        }


class TestPayloadHash:

    @pytest.mark.parametrize("payload", [
        {},
        {"value": 100},
        {"value": None},
        {"active": True},
        {"nested": {"value": [1, 2, 3]}},
        {"text": "Unicode \u09ac\u09be\u0982\u09b2\u09be"},
    ])
    def test_valid_hash(self, payload):

        result = DataRecordRepository.calculate_payload_hash(
            payload
        )

        assert len(result) == 64

        assert all(
            character in "0123456789abcdef"
            for character in result
        )

    def test_known_hash(self):

        assert DataRecordRepository.calculate_payload_hash(
            {}
        ) == (
            "44136fa355b3678a1146ad16f7e8649e"
            "94fb4fc21fe77e8310c060f61caaff8a"
        )

    def test_key_order_independent(self):

        first = {"a": 1, "b": 2}
        second = {"b": 2, "a": 1}

        assert (
            DataRecordRepository.calculate_payload_hash(first)
            ==
            DataRecordRepository.calculate_payload_hash(second)
        )

    def test_nested_key_order_independent(self):

        first = {"data": {"a": 1, "b": 2}}
        second = {"data": {"b": 2, "a": 1}}

        assert (
            DataRecordRepository.calculate_payload_hash(first)
            ==
            DataRecordRepository.calculate_payload_hash(second)
        )

    def test_different_values(self):

        assert (
            DataRecordRepository.calculate_payload_hash(
                {"value": 1}
            )
            !=
            DataRecordRepository.calculate_payload_hash(
                {"value": 2}
            )
        )

    def test_array_order_matters(self):

        assert (
            DataRecordRepository.calculate_payload_hash(
                {"value": [1, 2]}
            )
            !=
            DataRecordRepository.calculate_payload_hash(
                {"value": [2, 1]}
            )
        )

    @pytest.mark.parametrize("payload", [
        None,
        [],
        True,
        100,
        "invalid",
        {"value": float("nan")},
        {"value": float("inf")},
        {"value": float("-inf")},
        {"value": "bad\x00text"},
        {"value": "\ud800"},
        {"bad\x00key": "value"},
        {123: "invalid"},
        {"value": object()},
    ])
    def test_invalid_payload(self, payload):

        with pytest.raises(ValueError):

            DataRecordRepository.calculate_payload_hash(
                payload
            )


class TestInsertion:

    def test_single_insert(
        self, repository, owners, datasets
    ):

        record = repository.insert_owned(
            owners[0].id,
            datasets[0].id,
            {"payload": {"temperature": 25}},
        )

        assert record.dataset_id == datasets[0].id
        assert record.validation_status == "pending"
        assert record.validation_errors == []
        assert len(record.payload_hash) == 64
        assert datasets[0].record_count == 1

    @pytest.mark.parametrize("size", [
        1, 2, 10, 50, 100, 1000,
    ])
    def test_batch_insert(
        self, repository, owners, datasets, size
    ):

        result = repository.insert_owned_batch(
            owners[0].id,
            datasets[0].id,
            [
                {"payload": {"value": index}}
                for index in range(size)
            ],
        )

        assert isinstance(result, RecordBatchResult)
        assert result.total_received == size
        assert result.accepted_count == size
        assert result.duplicate_count == 0
        assert len(set(result.record_ids)) == size
        assert datasets[0].record_count == size

    @pytest.mark.parametrize("size", [0, 1001])
    def test_invalid_batch_size(
        self, repository, owners, datasets, size
    ):

        with pytest.raises(ValueError):

            repository.insert_owned_batch(
                owners[0].id,
                datasets[0].id,
                [{"payload": {}}] * size,
            )

        assert datasets[0].record_count == 0

    @pytest.mark.parametrize("value", [
        None, True, 123, {}, "invalid", b"invalid",
    ])
    def test_invalid_batch_type(
        self, repository, owners, datasets, value
    ):

        with pytest.raises(ValueError):

            repository.insert_owned_batch(
                owners[0].id,
                datasets[0].id,
                value,
            )

    @pytest.mark.parametrize("field", [
        "id",
        "dataset_id",
        "payload_hash",
        "validation_status",
        "validation_errors",
        "ingested_at",
        "created_at",
        "unknown_field",
    ])
    def test_protected_fields(
        self, repository, owners, datasets, field
    ):

        with pytest.raises(ValueError):

            repository.insert_owned(
                owners[0].id,
                datasets[0].id,
                {"payload": {}, field: "forbidden"},
            )

    @pytest.mark.parametrize("field", [
        "external_id", "idempotency_key",
    ])
    @pytest.mark.parametrize("value", [
        "", 123, True, [],
        "x" * 256, "bad\x00text", "\ud800",
    ])
    def test_invalid_text(
        self, repository, owners, datasets,
        field, value,
    ):

        with pytest.raises(ValueError):

            repository.insert_owned(
                owners[0].id,
                datasets[0].id,
                {"payload": {}, field: value},
            )

    def test_missing_payload(
        self, repository, owners, datasets
    ):

        with pytest.raises(ValueError):

            repository.insert_owned(
                owners[0].id,
                datasets[0].id,
                {},
            )

    @pytest.mark.parametrize("timestamp", [
        datetime(2027, 1, 1),
        "2027-01-01",
        100,
        True,
    ])
    def test_invalid_event_timestamp(
        self, repository, owners, datasets, timestamp
    ):

        with pytest.raises(ValueError):

            repository.insert_owned(
                owners[0].id,
                datasets[0].id,
                {
                    "payload": {},
                    "event_timestamp": timestamp,
                },
            )

    def test_invalid_batch_is_atomic(
        self, repository, owners, datasets
    ):

        with pytest.raises(ValueError):

            repository.insert_owned_batch(
                owners[0].id,
                datasets[0].id,
                [
                    {"payload": {"valid": True}},
                    {"payload": None},
                ],
            )

        assert datasets[0].record_count == 0

        assert repository.count_records(
            owners[0].id
        ) == 0


class TestIdempotency:

    def test_duplicate_key(
        self, repository, owners, datasets
    ):

        data = {
            "payload": {"value": 100},
            "idempotency_key": "event-1",
        }

        first = repository.insert_owned(
            owners[0].id,
            datasets[0].id,
            data,
        )

        second = repository.insert_owned(
            owners[0].id,
            datasets[0].id,
            data,
        )

        assert first is not None
        assert second is None
        assert datasets[0].record_count == 1

    def test_duplicate_inside_batch(
        self, repository, owners, datasets
    ):

        result = repository.insert_owned_batch(
            owners[0].id,
            datasets[0].id,
            [
                {"payload": {}, "idempotency_key": "same"},
                {"payload": {}, "idempotency_key": "same"},
                {"payload": {}, "idempotency_key": "new"},
            ],
        )

        assert result.accepted_count == 2
        assert result.duplicate_count == 1
        assert datasets[0].record_count == 2

    def test_duplicate_across_batches(
        self, repository, owners, datasets
    ):

        data = [
            {
                "payload": {"value": index},
                "idempotency_key": f"key-{index}",
            }
            for index in range(5)
        ]

        repository.insert_owned_batch(
            owners[0].id,
            datasets[0].id,
            data,
        )

        timestamp = datasets[0].last_ingested_at

        result = repository.insert_owned_batch(
            owners[0].id,
            datasets[0].id,
            data,
        )

        assert result.accepted_count == 0
        assert result.duplicate_count == 5
        assert datasets[0].record_count == 5
        assert datasets[0].last_ingested_at == timestamp

    def test_null_keys_allow_repeated_payloads(
        self, repository, owners, datasets
    ):

        result = repository.insert_owned_batch(
            owners[0].id,
            datasets[0].id,
            [{"payload": {"value": 10}}] * 5,
        )

        assert result.accepted_count == 5
        assert result.duplicate_count == 0
        assert datasets[0].record_count == 5

        assert len({
            record.payload_hash
            for record in result.records
        }) == 1

    def test_key_is_dataset_specific(
        self, repository, owners, datasets
    ):

        data = {
            "payload": {},
            "idempotency_key": "same-key",
        }

        for dataset in datasets[:2]:

            result = repository.insert_owned(
                owners[0].id,
                dataset.id,
                data,
            )

            assert result is not None
            assert dataset.record_count == 1

    def test_duplicate_does_not_overwrite(
        self, repository, owners, datasets
    ):

        first = repository.insert_owned(
            owners[0].id,
            datasets[0].id,
            {
                "payload": {"value": 1},
                "idempotency_key": "same-key",
            },
        )

        second = repository.insert_owned(
            owners[0].id,
            datasets[0].id,
            {
                "payload": {"value": 2},
                "idempotency_key": "same-key",
            },
        )

        assert second is None
        assert first.payload == {"value": 1}

    def test_key_lookup(
        self, repository, owners, datasets, records
    ):

        result = repository.get_by_idempotency_key(
            owners[0].id,
            datasets[0].id,
            "key-0",
        )

        assert result is records[0]


class TestOwnership:

    def test_owned_lookup(
        self, repository, owners, records
    ):

        assert repository.get_owned_by_id(
            records[0].id,
            owners[0].id,
        ) is records[0]

    def test_cross_owner_lookup(
        self, repository, owners, records
    ):

        assert repository.get_owned_by_id(
            records[5].id,
            owners[0].id,
        ) is None

    def test_missing_record(
        self, repository, owners
    ):

        assert repository.get_owned_by_id(
            uuid4(),
            owners[0].id,
        ) is None

    @pytest.mark.parametrize(
        "index,expected",
        [(0, True), (4, True), (5, False)],
    )
    def test_exists(
        self, repository, owners, records,
        index, expected,
    ):

        assert repository.record_exists(
            records[index].id,
            owners[0].id,
        ) is expected

    def test_cross_owner_insertion(
        self, repository, owners, datasets
    ):

        with pytest.raises(LookupError):

            repository.insert_owned(
                owners[0].id,
                datasets[2].id,
                {"payload": {}},
            )

    def test_missing_dataset(
        self, repository, owners
    ):

        with pytest.raises(LookupError):

            repository.insert_owned(
                owners[0].id,
                uuid4(),
                {"payload": {}},
            )

    def test_cross_owner_key_lookup(
        self, repository, owners, datasets, records
    ):

        assert repository.get_by_idempotency_key(
            owners[0].id,
            datasets[2].id,
            "key-0",
        ) is None

    def test_cross_owner_hash_lookup(
        self, repository, owners, datasets, records
    ):

        result = repository.find_by_payload_hash(
            owners[0].id,
            datasets[2].id,
            records[5].payload_hash,
        )

        assert result.total == 0

    @pytest.mark.parametrize("owner", [
        None, "", True, 123, [],
    ])
    def test_invalid_owner(
        self, repository, owner
    ):

        with pytest.raises(ValueError):
            repository.list_records(owner)


class TestFiltering:

    @pytest.mark.parametrize(
        "filters,expected",
        [
            ({}, 5),
            ({"validation_status": "pending"}, 3),
            ({"validation_status": "valid"}, 1),
            ({"validation_status": "invalid"}, 1),
            ({"external_id": "event-0"}, 1),
            ({"external_id": "missing"}, 0),
            ({"external_id": "EVENT-0"}, 0),
            (
                {
                    "external_id": "event-1",
                    "validation_status": "valid",
                },
                1,
            ),
            (
                {
                    "external_id": "event-1",
                    "validation_status": "invalid",
                },
                0,
            ),
        ],
    )
    def test_filters(
        self, repository, owners, records,
        filters, expected,
    ):

        result = repository.list_records(
            owners[0].id,
            **filters,
        )

        assert isinstance(result, PageResult)
        assert result.total == expected
        assert len(result.items) == expected
        assert records[5] not in result.items

        assert repository.count_records(
            owners[0].id,
            **filters,
        ) == expected

    @pytest.mark.parametrize(
        "index,expected",
        [(0, 5), (1, 0), (2, 0), (3, 0)],
    )
    def test_dataset_filter(
        self, repository, owners, datasets, records,
        index, expected,
    ):

        assert repository.count_records(
            owners[0].id,
            dataset_id=datasets[index].id,
        ) == expected

    def test_hash_filter(
        self, repository, owners, datasets, records
    ):

        result = repository.find_by_payload_hash(
            owners[0].id,
            datasets[0].id,
            records[0].payload_hash,
        )

        assert result.items == [records[0]]

    @pytest.mark.parametrize(
        "lower,upper,expected",
        [
            (0, 4, 5),
            (1, 3, 3),
            (2, 2, 1),
            (-10, -1, 0),
            (5, 10, 0),
        ],
    )
    def test_event_range(
        self, repository, owners, records,
        lower, upper, expected,
    ):

        start = records[0].event_timestamp

        result = repository.list_records(
            owners[0].id,
            event_from=start + timedelta(seconds=lower),
            event_to=start + timedelta(seconds=upper),
        )

        assert result.total == expected

    def test_ingestion_range(
        self, repository, owners, records
    ):

        timestamps = [
            record.ingested_at
            for record in records[:5]
        ]

        result = repository.list_records(
            owners[0].id,
            ingested_from=min(timestamps),
            ingested_to=max(timestamps),
        )

        assert result.total == 5

    @pytest.mark.parametrize("filters", [
        {"dataset_id": "invalid"},
        {"external_id": ""},
        {"validation_status": "unknown"},
        {"validation_status": True},
        {"payload_hash": "invalid"},
        {"payload_hash": "A" * 64},
        {"payload_hash": "g" * 64},
        {"event_from": datetime(2027, 1, 1)},
        {"event_to": "invalid"},
        {"ingested_from": True},
        {"ingested_to": 100},
    ])
    def test_invalid_filters(
        self, repository, owners, filters
    ):

        with pytest.raises(ValueError):

            repository.list_records(
                owners[0].id,
                **filters,
            )

    @pytest.mark.parametrize("prefix", [
        "event", "ingested",
    ])
    def test_reversed_range(
        self, repository, owners, prefix
    ):

        now = datetime.now(timezone.utc)

        with pytest.raises(ValueError):

            repository.list_records(
                owners[0].id,
                **{
                    f"{prefix}_from": now,
                    f"{prefix}_to": now - timedelta(days=1),
                },
            )


class TestSortingAndPagination:

    @pytest.mark.parametrize("field", [
        "id",
        "external_id",
        "validation_status",
        "event_timestamp",
        "ingested_at",
        "created_at",
    ])
    @pytest.mark.parametrize("order", [
        "asc", "desc",
    ])
    def test_sorting(
        self, repository, owners, records,
        field, order,
    ):

        result = repository.list_records(
            owners[0].id,
            sort_by=field,
            sort_order=order,
        )

        values = [
            getattr(record, field)
            for record in result.items
        ]

        assert values == sorted(
            values,
            reverse=(order == "desc"),
        )

    @pytest.mark.parametrize("field", [
        "payload",
        "payload_hash",
        "idempotency_key",
        "dataset_id",
        "validation_errors",
        "__dict__",
        "",
    ])
    def test_invalid_sort(
        self, repository, owners, field
    ):

        with pytest.raises(ValueError):

            repository.list_records(
                owners[0].id,
                sort_by=field,
            )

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
        self, repository, owners, records,
        limit, offset, expected,
    ):

        result = repository.list_records(
            owners[0].id,
            limit=limit,
            offset=offset,
        )

        assert result.total == 5
        assert len(result.items) == expected

    @pytest.mark.parametrize("options", [
        {"limit": 0},
        {"limit": 101},
        {"limit": True},
        {"offset": -1},
        {"offset": 2147483648},
        {"sort_order": "ASC"},
    ])
    def test_invalid_pagination(
        self, repository, owners, options
    ):

        with pytest.raises(ValueError):

            repository.list_records(
                owners[0].id,
                **options,
            )

    def test_page_does_not_overlap(
        self, repository, owners, records
    ):

        first = repository.list_records(
            owners[0].id,
            limit=2,
            offset=0,
        )

        second = repository.list_records(
            owners[0].id,
            limit=2,
            offset=2,
        )

        assert {
            record.id for record in first.items
        }.isdisjoint({
            record.id for record in second.items
        })


class TestValidation:

    @pytest.mark.parametrize("status,errors", [
        ("pending", []),
        ("valid", []),
        ("invalid", [{"code": "INVALID"}]),
    ])
    def test_validation_update(
        self, repository, owners, records,
        status, errors,
    ):

        original_payload = records[0].payload
        original_hash = records[0].payload_hash

        result = repository.update_validation(
            records[0].id,
            owners[0].id,
            status,
            errors,
        )

        assert result.validation_status == status
        assert result.validation_errors == errors
        assert result.payload == original_payload
        assert result.payload_hash == original_hash

    @pytest.mark.parametrize("status", [
        "", "unknown", "VALID", True, 100, None,
    ])
    def test_invalid_status(
        self, repository, owners, records, status
    ):

        with pytest.raises(ValueError):

            repository.update_validation(
                records[0].id,
                owners[0].id,
                status,
            )

    @pytest.mark.parametrize("status,errors", [
        ("pending", [{"error": "unexpected"}]),
        ("valid", [{"error": "unexpected"}]),
        ("invalid", []),
        ("invalid", None),
        ("invalid", {}),
        ("invalid", "error"),
        ("invalid", [float("nan")]),
        ("invalid", ["bad\x00text"]),
        ("invalid", [object()]),
    ])
    def test_invalid_errors(
        self, repository, owners, records,
        status, errors,
    ):

        with pytest.raises(ValueError):

            repository.update_validation(
                records[0].id,
                owners[0].id,
                status,
                errors,
            )

    def test_cross_owner_validation(
        self, repository, owners, records
    ):

        with pytest.raises(LookupError):

            repository.update_validation(
                records[5].id,
                owners[0].id,
                "valid",
            )

        assert records[5].validation_status == "pending"

    @pytest.mark.parametrize("field", [
        "payload",
        "payload_hash",
        "dataset_id",
        "external_id",
        "idempotency_key",
        "event_timestamp",
        "validation_status",
        "validation_errors",
        "ingested_at",
        "created_at",
    ])
    def test_generic_update_prohibited(
        self, repository, records, field
    ):

        with pytest.raises(ValueError):

            repository.update(
                records[0],
                {field: "forbidden"},
            )


class TestDeletion:

    def test_delete_and_decrement(
        self, repository, owners, datasets, records
    ):

        record_id = records[0].id

        repository.delete_owned(
            record_id,
            owners[0].id,
        )

        assert not repository.record_exists(
            record_id,
            owners[0].id,
        )

        assert datasets[0].record_count == 4

    def test_cross_owner_delete(
        self, repository, owners, datasets, records
    ):

        with pytest.raises(LookupError):

            repository.delete_owned(
                records[5].id,
                owners[0].id,
            )

        assert datasets[2].record_count == 1

    def test_missing_delete(
        self, repository, owners
    ):

        with pytest.raises(LookupError):

            repository.delete_owned(
                uuid4(),
                owners[0].id,
            )

    def test_counter_underflow_is_atomic(
        self, repository, owners, datasets,
        records, db_session,
    ):

        target = records[0]

        datasets[0].record_count = 0
        db_session.flush()

        with pytest.raises(ValueError):

            repository.delete_owned(
                target.id,
                owners[0].id,
            )

        assert repository.record_exists(
            target.id,
            owners[0].id,
        )

        assert datasets[0].record_count == 0


class TestTransactions:

    def test_batch_rollback(
        self, repository, owners, datasets, db_session
    ):

        transaction = db_session.begin_nested()

        result = repository.insert_owned_batch(
            owners[0].id,
            datasets[0].id,
            [{"payload": {}}] * 10,
        )

        assert result.accepted_count == 10
        assert datasets[0].record_count == 10

        transaction.rollback()

        assert repository.count_records(
            owners[0].id
        ) == 0

        assert datasets[0].record_count == 0
        assert datasets[0].last_ingested_at is None

    def test_counter_overflow_rolls_back_insertion(
        self, repository, owners, datasets, db_session
    ):

        datasets[0].record_count = MAX_BIGINT
        db_session.flush()

        with pytest.raises(ValueError):

            repository.insert_owned(
                owners[0].id,
                datasets[0].id,
                {"payload": {"value": 1}},
            )

        assert repository.count_records(
            owners[0].id
        ) == 0

        assert datasets[0].record_count == MAX_BIGINT

    def test_counter_failure_rolls_back_insertion(
        self, repository, owners, datasets
    ):

        with patch.object(
            DatasetRepository,
            "increment_record_count",
            side_effect=RuntimeError("Counter failure"),
        ):

            with pytest.raises(RuntimeError):

                repository.insert_owned(
                    owners[0].id,
                    datasets[0].id,
                    {"payload": {}},
                )

        assert repository.count_records(
            owners[0].id
        ) == 0

        assert datasets[0].record_count == 0

    def test_delete_rollback(
        self, repository, owners, datasets,
        records, db_session,
    ):

        record_id = records[0].id

        transaction = db_session.begin_nested()

        repository.delete_owned(
            record_id,
            owners[0].id,
        )

        assert datasets[0].record_count == 4

        transaction.rollback()

        assert datasets[0].record_count == 5

        assert repository.record_exists(
            record_id,
            owners[0].id,
        )

    def test_validation_rollback(
        self, repository, owners, records, db_session
    ):

        transaction = db_session.begin_nested()

        repository.update_validation(
            records[0].id,
            owners[0].id,
            "invalid",
            [{"code": "TEST"}],
        )

        transaction.rollback()

        assert records[0].validation_status == "pending"
        assert records[0].validation_errors == []

    def test_no_outer_commit_or_rollback(
        self, repository, owners, datasets, db_session
    ):

        with (
            patch.object(db_session, "commit") as commit,
            patch.object(db_session, "rollback") as rollback,
        ):

            repository.insert_owned_batch(
                owners[0].id,
                datasets[0].id,
                [{"payload": {}}] * 3,
            )

            commit.assert_not_called()
            rollback.assert_not_called()

    def test_record_counter_matches_actual_rows(
        self, repository, owners, datasets
    ):

        repository.insert_owned_batch(
            owners[0].id,
            datasets[0].id,
            [
                {
                    "payload": {"value": index},
                    "idempotency_key": f"key-{index}",
                }
                for index in range(10)
            ],
        )

        repository.insert_owned_batch(
            owners[0].id,
            datasets[0].id,
            [
                {
                    "payload": {"value": index},
                    "idempotency_key": f"key-{index}",
                }
                for index in range(5, 15)
            ],
        )

        assert datasets[0].record_count == 15

        page = repository.list_records(
            owners[0].id,
            dataset_id=datasets[0].id,
        )

        repository.delete_owned(
            page.items[0].id,
            owners[0].id,
        )

        assert datasets[0].record_count == 14

        assert repository.count_records(
            owners[0].id,
            dataset_id=datasets[0].id,
        ) == 14
