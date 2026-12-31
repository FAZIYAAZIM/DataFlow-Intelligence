import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.user import User
from app.models.data_source import DataSource
from app.models.dataset import Dataset


@pytest.fixture
def test_user(db_session):
    user = User(
        full_name="Dataset Test User",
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
        name="Test Data Source",
        source_type="rest_api",
        configuration={},
    )

    db_session.add(source)
    db_session.flush()

    return source


def test_create_dataset(db_session, test_source):
    dataset = Dataset(
        data_source_id=test_source.id,
        name="Sales Dataset",
        description="Sales transaction records",
    )

    db_session.add(dataset)
    db_session.flush()

    assert isinstance(dataset.id, uuid.UUID)
    assert dataset.name == "Sales Dataset"
    assert dataset.data_source_id == test_source.id


def test_default_values(db_session, test_source):
    dataset = Dataset(
        data_source_id=test_source.id,
        name="Default Dataset",
    )

    db_session.add(dataset)
    db_session.flush()

    assert dataset.record_count == 0
    assert dataset.is_active is True
    assert dataset.schema_definition == {}
    assert dataset.metadata_info == {}
    assert dataset.description is None
    assert dataset.last_ingested_at is None


def test_jsonb_storage(db_session, test_source):
    schema = {
        "fields": [
            {
                "name": "transaction_id",
                "type": "string",
                "required": True,
            },
            {
                "name": "amount",
                "type": "float",
                "required": True,
            },
        ]
    }

    metadata = {
        "category": "finance",
        "version": 1,
        "tags": ["sales", "analytics"],
    }

    dataset = Dataset(
        data_source_id=test_source.id,
        name="JSONB Dataset",
        schema_definition=schema,
        metadata_info=metadata,
    )

    db_session.add(dataset)
    db_session.flush()
    db_session.refresh(dataset)

    assert dataset.schema_definition == schema
    assert dataset.metadata_info == metadata


def test_timestamps(db_session, test_source):
    dataset = Dataset(
        data_source_id=test_source.id,
        name="Timestamp Dataset",
    )

    db_session.add(dataset)
    db_session.flush()
    db_session.refresh(dataset)

    assert dataset.created_at is not None
    assert dataset.updated_at is not None
    assert dataset.created_at.utcoffset() is not None
    assert dataset.updated_at.utcoffset() is not None


def test_duplicate_dataset_name(db_session, test_source):
    first = Dataset(
        data_source_id=test_source.id,
        name="Duplicate Dataset",
    )

    second = Dataset(
        data_source_id=test_source.id,
        name="Duplicate Dataset",
    )

    db_session.add(first)
    db_session.flush()

    db_session.add(second)

    with pytest.raises(IntegrityError) as exc:
        db_session.flush()

    assert (
        exc.value.orig.diag.constraint_name
        == "uq_datasets_source_name"
    )

    db_session.rollback()


def test_same_name_different_sources(
    db_session,
    test_source,
    test_user,
):
    second_source = DataSource(
        user_id=test_user.id,
        name="Second Source",
        source_type="csv",
    )

    db_session.add(second_source)
    db_session.flush()

    first = Dataset(
        data_source_id=test_source.id,
        name="Shared Dataset",
    )

    second = Dataset(
        data_source_id=second_source.id,
        name="Shared Dataset",
    )

    db_session.add_all([first, second])
    db_session.flush()

    assert first.id != second.id
    assert first.name == second.name


def test_negative_record_count(db_session, test_source):
    dataset = Dataset(
        data_source_id=test_source.id,
        name="Invalid Dataset",
        record_count=-10,
    )

    db_session.add(dataset)

    with pytest.raises(IntegrityError) as exc:
        db_session.flush()

    assert (
        exc.value.orig.diag.constraint_name
        == "ck_datasets_record_count_nonnegative"
    )

    db_session.rollback()


def test_invalid_foreign_key(db_session):
    dataset = Dataset(
        data_source_id=uuid.uuid4(),
        name="Orphan Dataset",
    )

    db_session.add(dataset)

    with pytest.raises(IntegrityError) as exc:
        db_session.flush()

    assert exc.value.orig.sqlstate == "23503"

    db_session.rollback()


def test_multiple_datasets(db_session, test_source):
    datasets = [
        Dataset(
            data_source_id=test_source.id,
            name=f"Dataset {i}",
        )
        for i in range(3)
    ]

    db_session.add_all(datasets)
    db_session.flush()

    statement = select(Dataset).where(
        Dataset.data_source_id == test_source.id
    )

    results = db_session.scalars(statement).all()

    assert len(results) == 3


def test_data_source_cascade_delete(
    db_session,
    test_source,
):
    dataset = Dataset(
        data_source_id=test_source.id,
        name="Cascade Dataset",
    )

    db_session.add(dataset)
    db_session.flush()

    dataset_id = dataset.id

    db_session.delete(test_source)
    db_session.flush()
    db_session.expire_all()

    result = db_session.scalar(
        select(Dataset).where(Dataset.id == dataset_id)
    )

    assert result is None


def test_user_multilevel_cascade(
    db_session,
    test_user,
    test_source,
):
    dataset = Dataset(
        data_source_id=test_source.id,
        name="Multilevel Cascade Dataset",
    )

    db_session.add(dataset)
    db_session.flush()

    dataset_id = dataset.id
    source_id = test_source.id

    db_session.delete(test_user)
    db_session.flush()
    db_session.expire_all()

    source = db_session.scalar(
        select(DataSource).where(
            DataSource.id == source_id
        )
    )

    result = db_session.scalar(
        select(Dataset).where(
            Dataset.id == dataset_id
        )
    )

    assert source is None
    assert result is None