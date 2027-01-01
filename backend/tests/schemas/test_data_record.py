
import uuid
from datetime import datetime, timezone, timedelta

import pytest
from pydantic import ValidationError

from app.models import DataRecord

from app.schemas import (
    DataRecordBase,
    DataRecordCreate,
    DataRecordBulkCreate,
    DataRecordBulkResponse,
    DataRecordResponse,
    DataRecordFilter,
    DataRecordListResponse,
    ValidationStatus,
    PaginationMeta,
)


# ============================================================
# Shared fixtures
# ============================================================


@pytest.fixture
def record_data():
    return {
        "dataset_id": uuid.uuid4(),
        "external_id": "record-001",
        "payload": {
            "sales": 15000,
            "quantity": 20,
            "currency": "INR",
        },
        "idempotency_key": "request-001",
        "event_timestamp": datetime.now(timezone.utc),
    }


# ============================================================
# DataRecord creation tests
# ============================================================


class TestDataRecordCreate:

    def test_valid_creation(self, record_data):
        record = DataRecordCreate(**record_data)

        assert record.dataset_id == record_data["dataset_id"]
        assert record.payload["sales"] == 15000
        assert record.external_id == "record-001"
        assert record.idempotency_key == "request-001"

    def test_minimum_required_fields(self):
        record = DataRecordCreate(
            dataset_id=uuid.uuid4(),
            payload={"value": 100},
        )

        assert record.external_id is None
        assert record.idempotency_key is None
        assert record.event_timestamp is None

    @pytest.mark.parametrize(
        "value",
        ["invalid", "", None, 123],
    )
    def test_invalid_dataset_id(self, record_data, value):
        record_data["dataset_id"] = value

        with pytest.raises(ValidationError):
            DataRecordCreate(**record_data)

    def test_uuid_string_conversion(self, record_data):
        dataset_id = record_data["dataset_id"]
        record_data["dataset_id"] = str(dataset_id)

        record = DataRecordCreate(**record_data)

        assert record.dataset_id == dataset_id

    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"value": 100},
            {"value": None},
            {"enabled": True},
            {"items": [1, 2, 3]},
            {"nested": {"value": 100}},
            {"text": "example"},
        ],
    )
    def test_valid_json_payloads(self, record_data, payload):
        record_data["payload"] = payload

        record = DataRecordCreate(**record_data)

        assert record.payload == payload

    @pytest.mark.parametrize(
        "payload",
        [
            None,
            [],
            "invalid",
            100,
            True,
            {"invalid": object()},
        ],
    )
    def test_invalid_payloads(self, record_data, payload):
        record_data["payload"] = payload

        with pytest.raises(ValidationError):
            DataRecordCreate(**record_data)

    @pytest.mark.parametrize(
        "field",
        ["external_id", "idempotency_key"],
    )
    @pytest.mark.parametrize(
        "value",
        ["", "A" * 256],
    )
    def test_invalid_identifiers(
        self, record_data, field, value
    ):
        record_data[field] = value

        with pytest.raises(ValidationError):
            DataRecordCreate(**record_data)

    @pytest.mark.parametrize(
        "field",
        ["external_id", "idempotency_key"],
    )
    @pytest.mark.parametrize(
        "value",
        [None, "A", "A" * 255],
    )
    def test_valid_identifiers(
        self, record_data, field, value
    ):
        record_data[field] = value

        record = DataRecordCreate(**record_data)

        assert getattr(record, field) == value

    def test_identifier_whitespace_preserved(self, record_data):
        record_data["external_id"] = "  record-001  "

        record = DataRecordCreate(**record_data)

        assert record.external_id == "  record-001  "

    def test_timezone_aware_event_timestamp(self, record_data):
        record = DataRecordCreate(**record_data)

        assert record.event_timestamp.utcoffset() is not None

    def test_naive_event_timestamp_rejected(self, record_data):
        record_data["event_timestamp"] = datetime(2027, 1, 1)

        with pytest.raises(ValidationError):
            DataRecordCreate(**record_data)

    @pytest.mark.parametrize(
        "field",
        ["dataset_id", "payload"],
    )
    def test_missing_required_fields(self, record_data, field):
        record_data.pop(field)

        with pytest.raises(ValidationError):
            DataRecordCreate(**record_data)

    @pytest.mark.parametrize(
        "field, value",
        [
            ("id", uuid.uuid4()),
            ("payload_hash", "a" * 64),
            ("validation_status", "valid"),
            ("validation_errors", []),
            ("ingested_at", "2027-01-01T00:00:00Z"),
            ("created_at", "2027-01-01T00:00:00Z"),
        ],
    )
    def test_server_controlled_fields(
        self, record_data, field, value
    ):
        record_data[field] = value

        with pytest.raises(ValidationError):
            DataRecordCreate(**record_data)


# ============================================================
# Bulk ingestion request tests
# ============================================================


class TestDataRecordBulkCreate:

    def test_valid_bulk_request(self):
        request = DataRecordBulkCreate(
            dataset_id=uuid.uuid4(),
            records=[
                {
                    "payload": {"sales": 100},
                    "idempotency_key": "key-1",
                },
                {
                    "payload": {"sales": 200},
                    "idempotency_key": "key-2",
                },
            ],
        )

        assert len(request.records) == 2
        assert isinstance(request.records[0], DataRecordBase)

    @pytest.mark.parametrize("count", [1, 10, 100, 1000])
    def test_valid_batch_sizes(self, count):
        request = DataRecordBulkCreate(
            dataset_id=uuid.uuid4(),
            records=[
                {"payload": {"value": i}}
                for i in range(count)
            ],
        )

        assert len(request.records) == count

    @pytest.mark.parametrize("count", [0, 1001])
    def test_invalid_batch_sizes(self, count):
        with pytest.raises(ValidationError):
            DataRecordBulkCreate(
                dataset_id=uuid.uuid4(),
                records=[
                    {"payload": {"value": i}}
                    for i in range(count)
                ],
            )

    def test_duplicate_idempotency_keys_rejected(self):
        with pytest.raises(ValidationError):
            DataRecordBulkCreate(
                dataset_id=uuid.uuid4(),
                records=[
                    {
                        "payload": {"value": 100},
                        "idempotency_key": "same-key",
                    },
                    {
                        "payload": {"value": 200},
                        "idempotency_key": "same-key",
                    },
                ],
            )

    def test_multiple_null_keys_allowed(self):
        request = DataRecordBulkCreate(
            dataset_id=uuid.uuid4(),
            records=[
                {"payload": {"value": 100}},
                {"payload": {"value": 200}},
            ],
        )

        assert len(request.records) == 2

    def test_invalid_nested_record_rejected(self):
        with pytest.raises(ValidationError):
            DataRecordBulkCreate(
                dataset_id=uuid.uuid4(),
                records=[
                    {"payload": {"value": 100}},
                    {"payload": []},
                ],
            )

    def test_nested_dataset_override_rejected(self):
        with pytest.raises(ValidationError):
            DataRecordBulkCreate(
                dataset_id=uuid.uuid4(),
                records=[
                    {
                        "dataset_id": uuid.uuid4(),
                        "payload": {"value": 100},
                    }
                ],
            )

    def test_missing_records_rejected(self):
        with pytest.raises(ValidationError):
            DataRecordBulkCreate(
                dataset_id=uuid.uuid4(),
            )


# ============================================================
# ORM response fixture
# ============================================================


@pytest.fixture
def orm_record():
    now = datetime.now(timezone.utc)

    return DataRecord(
        id=uuid.uuid4(),
        dataset_id=uuid.uuid4(),
        external_id="record-001",
        payload={"sales": 15000},
        payload_hash="a" * 64,
        idempotency_key="key-001",
        validation_status="valid",
        validation_errors=[],
        event_timestamp=now,
        ingested_at=now,
        created_at=now,
    )


# ============================================================
# DataRecord response tests
# ============================================================


class TestDataRecordResponse:

    def test_orm_serialization(self, orm_record):
        response = DataRecordResponse.model_validate(
            orm_record
        )

        assert response.id == orm_record.id
        assert response.payload == orm_record.payload

    def test_response_fields(self, orm_record):
        response = DataRecordResponse.model_validate(
            orm_record
        )

        assert set(response.model_dump()) == {
            "id",
            "dataset_id",
            "external_id",
            "payload",
            "payload_hash",
            "idempotency_key",
            "validation_status",
            "validation_errors",
            "event_timestamp",
            "ingested_at",
            "created_at",
        }

    @pytest.mark.parametrize(
        "status",
        ["pending", "valid", "invalid"],
    )
    def test_valid_statuses(self, orm_record, status):
        orm_record.validation_status = status

        response = DataRecordResponse.model_validate(
            orm_record
        )

        assert response.validation_status == (
            ValidationStatus(status)
        )

    def test_invalid_status_rejected(self, orm_record):
        orm_record.validation_status = "unknown"

        with pytest.raises(ValidationError):
            DataRecordResponse.model_validate(orm_record)

    @pytest.mark.parametrize(
        "value",
        [None, "a" * 64, "0123456789abcdef" * 4],
    )
    def test_valid_payload_hash(self, orm_record, value):
        orm_record.payload_hash = value

        response = DataRecordResponse.model_validate(
            orm_record
        )

        assert response.payload_hash == value

    @pytest.mark.parametrize(
        "value",
        ["", "a" * 63, "a" * 65, "z" * 64, "A" * 64],
    )
    def test_invalid_payload_hash(self, orm_record, value):
        orm_record.payload_hash = value

        with pytest.raises(ValidationError):
            DataRecordResponse.model_validate(orm_record)

    def test_validation_errors_preserved(self, orm_record):
        orm_record.validation_status = "invalid"
        orm_record.validation_errors = [
            {
                "field": "sales",
                "message": "Invalid value",
            }
        ]

        response = DataRecordResponse.model_validate(
            orm_record
        )

        assert len(response.validation_errors) == 1

    @pytest.mark.parametrize(
        "field",
        ["event_timestamp", "ingested_at", "created_at"],
    )
    def test_naive_timestamp_rejected(self, orm_record, field):
        setattr(orm_record, field, datetime(2027, 1, 1))

        with pytest.raises(ValidationError):
            DataRecordResponse.model_validate(orm_record)


# ============================================================
# DataRecord filtering tests
# ============================================================


class TestDataRecordFilter:

    def test_default_filters(self):
        filters = DataRecordFilter()

        assert filters.limit == 20
        assert filters.offset == 0
        assert filters.sort_by == "ingested_at"

    def test_combined_filters(self):
        dataset_id = uuid.uuid4()

        filters = DataRecordFilter(
            dataset_id=dataset_id,
            validation_status="valid",
            external_id="record-001",
            limit=50,
        )

        assert filters.dataset_id == dataset_id
        assert filters.validation_status == ValidationStatus.VALID
        assert filters.limit == 50

    @pytest.mark.parametrize(
        "field",
        [
            "external_id",
            "validation_status",
            "event_timestamp",
            "ingested_at",
            "created_at",
        ],
    )
    def test_allowed_sort_fields(self, field):
        filters = DataRecordFilter(sort_by=field)

        assert filters.sort_by == field

    @pytest.mark.parametrize(
        "prefix",
        ["event", "ingested"],
    )
    def test_valid_date_ranges(self, prefix):
        now = datetime.now(timezone.utc)

        filters = DataRecordFilter(
            **{
                f"{prefix}_from": now,
                f"{prefix}_to": now + timedelta(days=1),
            }
        )

        assert getattr(filters, f"{prefix}_from") == now

    @pytest.mark.parametrize(
        "prefix",
        ["event", "ingested"],
    )
    def test_reversed_date_ranges(self, prefix):
        now = datetime.now(timezone.utc)

        with pytest.raises(ValidationError):
            DataRecordFilter(
                **{
                    f"{prefix}_from": now,
                    f"{prefix}_to": now - timedelta(days=1),
                }
            )

    @pytest.mark.parametrize(
        "data",
        [
            {"dataset_id": "invalid"},
            {"validation_status": "unknown"},
            {"external_id": ""},
            {"sort_by": "payload"},
            {"sort_by": "payload_hash"},
            {"sort_order": "invalid"},
            {"limit": 0},
            {"limit": 101},
            {"offset": -1},
            {"event_from": "2027-01-01T00:00:00"},
        ],
    )
    def test_invalid_filters(self, data):
        with pytest.raises(ValidationError):
            DataRecordFilter(**data)


# ============================================================
# Bulk ingestion response tests
# ============================================================


@pytest.fixture
def bulk_response_data():
    return {
        "dataset_id": uuid.uuid4(),
        "total_received": 5,
        "accepted_count": 3,
        "duplicate_count": 1,
        "rejected_count": 1,
        "record_ids": [
            uuid.uuid4(),
            uuid.uuid4(),
            uuid.uuid4(),
        ],
        "errors": [
            {"index": 4, "message": "Invalid payload"}
        ],
    }


class TestDataRecordBulkResponse:

    def test_valid_bulk_response(self, bulk_response_data):
        response = DataRecordBulkResponse(
            **bulk_response_data
        )

        assert response.total_received == 5
        assert response.accepted_count == 3
        assert response.duplicate_count == 1
        assert response.rejected_count == 1

    def test_all_records_accepted(self):
        response = DataRecordBulkResponse(
            dataset_id=uuid.uuid4(),
            total_received=2,
            accepted_count=2,
            duplicate_count=0,
            rejected_count=0,
            record_ids=[uuid.uuid4(), uuid.uuid4()],
        )

        assert response.accepted_count == 2

    def test_all_records_rejected(self):
        response = DataRecordBulkResponse(
            dataset_id=uuid.uuid4(),
            total_received=2,
            accepted_count=0,
            duplicate_count=0,
            rejected_count=2,
        )

        assert response.record_ids == []

    def test_all_records_duplicate(self):
        response = DataRecordBulkResponse(
            dataset_id=uuid.uuid4(),
            total_received=2,
            accepted_count=0,
            duplicate_count=2,
            rejected_count=0,
        )

        assert response.duplicate_count == 2

    @pytest.mark.parametrize(
        "changes",
        [
            {"total_received": 0},
            {"total_received": 1001},
            {"total_received": 6},
            {"accepted_count": -1},
            {"duplicate_count": -1},
            {"rejected_count": -1},
            {"accepted_count": 4},
            {"record_ids": []},
            {"record_ids": [uuid.uuid4()]},
            {"errors": ["invalid"]},
        ],
    )
    def test_invalid_bulk_response(
        self, bulk_response_data, changes
    ):
        bulk_response_data.update(changes)

        with pytest.raises(ValidationError):
            DataRecordBulkResponse(**bulk_response_data)

    def test_duplicate_record_ids_rejected(
        self, bulk_response_data
    ):
        record_id = uuid.uuid4()

        bulk_response_data["record_ids"] = [record_id] * 3

        with pytest.raises(ValidationError):
            DataRecordBulkResponse(**bulk_response_data)


# ============================================================
# Pagination tests
# ============================================================


class TestDataRecordListResponse:

    def test_empty_response(self):
        response = DataRecordListResponse(
            items=[],
            pagination=PaginationMeta(
                total=0,
                limit=20,
                offset=0,
            ),
        )

        assert response.items == []
        assert response.pagination.total_pages == 0

    def test_populated_response(self, orm_record):
        record = DataRecordResponse.model_validate(
            orm_record
        )

        response = DataRecordListResponse(
            items=[record],
            pagination=PaginationMeta(
                total=1,
                limit=20,
                offset=0,
            ),
        )

        assert len(response.items) == 1
        assert response.items[0].id == orm_record.id
