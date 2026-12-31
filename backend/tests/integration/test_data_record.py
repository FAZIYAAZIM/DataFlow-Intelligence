import uuid
import hashlib
import json

from datetime import datetime, timezone, timedelta

import pytest

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.user import User
from app.models.data_source import DataSource
from app.models.dataset import Dataset
from app.models.data_record import DataRecord


@pytest.fixture
def test_user(db_session):
    user = User(
        full_name="DataRecord Test User",
        email=f"test-{uuid.uuid4()}@example.com",
        hashed_password="test-only-placeholder",
    )

    db_session.add(user)
    db_session.flush()

    return user


@pytest.fixture
def test_source(db_session, test_user):
    source = DataSource(
        user_id=test_user.id,
        name="DataRecord Test Source",
        source_type="rest_api",
    )

    db_session.add(source)
    db_session.flush()

    return source


@pytest.fixture
def test_dataset(db_session, test_source):
    dataset = Dataset(
        data_source_id=test_source.id,
        name="DataRecord Test Dataset",
    )

    db_session.add(dataset)
    db_session.flush()

    return dataset


def test_create_data_record(db_session, test_dataset):
    record = DataRecord(
        dataset_id=test_dataset.id,
        external_id="ORD-1001",
        payload={
            "product": "Laptop",
            "quantity": 2,
            "amount": 90000,
        },
    )

    db_session.add(record)
    db_session.flush()

    assert isinstance(record.id, uuid.UUID)
    assert record.dataset_id == test_dataset.id
    assert record.external_id == "ORD-1001"


def test_jsonb_payload(db_session, test_dataset):
    payload = {
        "order_id": "ORD-1002",
        "customer": {
            "name": "Test Customer",
            "country": "India",
        },
        "items": [
            {"product": "Laptop", "quantity": 1},
            {"product": "Mouse", "quantity": 2},
        ],
        "paid": True,
    }

    record = DataRecord(
        dataset_id=test_dataset.id,
        payload=payload,
    )

    db_session.add(record)
    db_session.flush()
    db_session.refresh(record)

    assert record.payload == payload


def test_default_values(db_session, test_dataset):
    record = DataRecord(
        dataset_id=test_dataset.id,
        payload={"value": 100},
    )

    db_session.add(record)
    db_session.flush()

    assert record.validation_status == "pending"
    assert record.validation_errors == []
    assert record.external_id is None
    assert record.payload_hash is None
    assert record.idempotency_key is None
    assert record.event_timestamp is None


def test_timestamps(db_session, test_dataset):
    event_time = datetime.now(timezone.utc)

    record = DataRecord(
        dataset_id=test_dataset.id,
        payload={"value": 100},
        event_timestamp=event_time,
    )

    db_session.add(record)
    db_session.flush()
    db_session.refresh(record)

    assert record.event_timestamp == event_time
    assert record.ingested_at is not None
    assert record.created_at is not None

    assert record.event_timestamp.utcoffset() is not None
    assert record.ingested_at.utcoffset() is not None
    assert record.created_at.utcoffset() is not None


def test_duplicate_idempotency_key(
    db_session,
    test_dataset,
):
    first = DataRecord(
        dataset_id=test_dataset.id,
        payload={"value": 100},
        idempotency_key="request-001",
    )

    db_session.add(first)
    db_session.flush()

    second = DataRecord(
        dataset_id=test_dataset.id,
        payload={"value": 200},
        idempotency_key="request-001",
    )

    db_session.add(second)

    with pytest.raises(IntegrityError) as exc:
        db_session.flush()

    assert (
        exc.value.orig.diag.constraint_name
        == "uq_data_records_dataset_idempotency"
    )

    db_session.rollback()


def test_same_key_different_datasets(
    db_session,
    test_dataset,
    test_source,
):
    second_dataset = Dataset(
        data_source_id=test_source.id,
        name="Second Dataset",
    )

    db_session.add(second_dataset)
    db_session.flush()

    first = DataRecord(
        dataset_id=test_dataset.id,
        payload={"value": 100},
        idempotency_key="shared-key",
    )

    second = DataRecord(
        dataset_id=second_dataset.id,
        payload={"value": 200},
        idempotency_key="shared-key",
    )

    db_session.add_all([first, second])
    db_session.flush()

    assert first.id != second.id
    assert first.idempotency_key == second.idempotency_key


def test_multiple_null_idempotency_keys(
    db_session,
    test_dataset,
):
    records = [
        DataRecord(
            dataset_id=test_dataset.id,
            payload={"value": i},
        )
        for i in range(3)
    ]

    db_session.add_all(records)
    db_session.flush()

    results = db_session.scalars(
        select(DataRecord).where(
            DataRecord.dataset_id == test_dataset.id
        )
    ).all()

    assert len(results) == 3

    assert all(
        record.idempotency_key is None
        for record in results
    )


def test_supported_validation_statuses(
    db_session,
    test_dataset,
):
    statuses = ["pending", "valid", "invalid"]

    records = [
        DataRecord(
            dataset_id=test_dataset.id,
            payload={"status": status},
            validation_status=status,
        )
        for status in statuses
    ]

    db_session.add_all(records)
    db_session.flush()

    results = db_session.scalars(
        select(DataRecord).where(
            DataRecord.dataset_id == test_dataset.id
        )
    ).all()

    assert {
        record.validation_status
        for record in results
    } == set(statuses)


def test_unsupported_validation_status(
    db_session,
    test_dataset,
):
    record = DataRecord(
        dataset_id=test_dataset.id,
        payload={"value": 100},
        validation_status="unknown",
    )

    db_session.add(record)

    with pytest.raises(IntegrityError) as exc:
        db_session.flush()

    assert (
        exc.value.orig.diag.constraint_name
        == "ck_data_records_validation_status"
    )

    db_session.rollback()


def test_validation_error_storage(
    db_session,
    test_dataset,
):
    errors = [
        {
            "field": "amount",
            "message": "Expected a numeric value",
        },
        {
            "field": "order_id",
            "message": "Required field missing",
        },
    ]

    record = DataRecord(
        dataset_id=test_dataset.id,
        payload={"amount": "invalid"},
        validation_status="invalid",
        validation_errors=errors,
    )

    db_session.add(record)
    db_session.flush()
    db_session.refresh(record)

    assert record.validation_status == "invalid"
    assert record.validation_errors == errors


def test_payload_hash_lookup(
    db_session,
    test_dataset,
):
    payload = {
        "product": "Laptop",
        "quantity": 2,
    }

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    )

    payload_hash = hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()

    record = DataRecord(
        dataset_id=test_dataset.id,
        payload=payload,
        payload_hash=payload_hash,
    )

    db_session.add(record)
    db_session.flush()

    result = db_session.scalar(
        select(DataRecord).where(
            DataRecord.dataset_id == test_dataset.id,
            DataRecord.payload_hash == payload_hash,
        )
    )

    assert result is not None
    assert result.id == record.id
    assert len(result.payload_hash) == 64


def test_event_timestamp_filtering(
    db_session,
    test_dataset,
):
    now = datetime.now(timezone.utc)

    records = [
        DataRecord(
            dataset_id=test_dataset.id,
            payload={"value": 1},
            event_timestamp=now - timedelta(days=2),
        ),
        DataRecord(
            dataset_id=test_dataset.id,
            payload={"value": 2},
            event_timestamp=now - timedelta(hours=2),
        ),
        DataRecord(
            dataset_id=test_dataset.id,
            payload={"value": 3},
            event_timestamp=now,
        ),
    ]

    db_session.add_all(records)
    db_session.flush()

    results = db_session.scalars(
        select(DataRecord).where(
            DataRecord.dataset_id == test_dataset.id,
            DataRecord.event_timestamp
            >= now - timedelta(days=1),
        )
    ).all()

    assert len(results) == 2

    assert {
        record.payload["value"]
        for record in results
    } == {2, 3}


def test_invalid_dataset_foreign_key(db_session):
    record = DataRecord(
        dataset_id=uuid.uuid4(),
        payload={"value": 100},
    )

    db_session.add(record)

    with pytest.raises(IntegrityError) as exc:
        db_session.flush()

    assert exc.value.orig.sqlstate == "23503"

    db_session.rollback()


def test_multiple_records(db_session, test_dataset):
    records = [
        DataRecord(
            dataset_id=test_dataset.id,
            payload={"value": i},
        )
        for i in range(10)
    ]

    db_session.add_all(records)
    db_session.flush()

    results = db_session.scalars(
        select(DataRecord).where(
            DataRecord.dataset_id == test_dataset.id
        )
    ).all()

    assert len(results) == 10

    assert {
        record.payload["value"]
        for record in results
    } == set(range(10))


def test_dataset_cascade_delete(
    db_session,
    test_dataset,
):
    record = DataRecord(
        dataset_id=test_dataset.id,
        payload={"value": 100},
    )

    db_session.add(record)
    db_session.flush()

    record_id = record.id

    db_session.delete(test_dataset)
    db_session.flush()
    db_session.expire_all()

    result = db_session.scalar(
        select(DataRecord).where(
            DataRecord.id == record_id
        )
    )

    assert result is None


def test_user_multilevel_cascade(
    db_session,
    test_user,
    test_source,
    test_dataset,
):
    record = DataRecord(
        dataset_id=test_dataset.id,
        payload={"value": 100},
    )

    db_session.add(record)
    db_session.flush()

    source_id = test_source.id
    dataset_id = test_dataset.id
    record_id = record.id

    db_session.delete(test_user)
    db_session.flush()
    db_session.expire_all()

    source = db_session.scalar(
        select(DataSource).where(
            DataSource.id == source_id
        )
    )

    dataset = db_session.scalar(
        select(Dataset).where(
            Dataset.id == dataset_id
        )
    )

    result = db_session.scalar(
        select(DataRecord).where(
            DataRecord.id == record_id
        )
    )

    assert source is None
    assert dataset is None
    assert result is None