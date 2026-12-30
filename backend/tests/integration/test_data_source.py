import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.user import User
from app.models.data_source import DataSource


@pytest.fixture
def test_user(db_session):

    user = User(
        full_name="Integration Test User",
        email=f"test-{uuid.uuid4()}@example.com",
        hashed_password="test-only-placeholder",
    )

    db_session.add(user)
    db_session.flush()

    return user


def test_create_data_source(db_session, test_user):

    source = DataSource(
        user_id=test_user.id,
        name="Weather API",
        description="Weather data integration",
        source_type="rest_api",
        configuration={
            "url": "https://api.example.com/weather",
            "method": "GET",
        },
    )

    db_session.add(source)
    db_session.flush()

    assert source.id is not None
    assert isinstance(source.id, uuid.UUID)
    assert source.name == "Weather API"
    assert source.user_id == test_user.id


def test_jsonb_configuration(db_session, test_user):

    configuration = {
        "url": "https://api.example.com/data",
        "polling_interval": 60,
        "headers": {
            "Accept": "application/json"
        },
    }

    source = DataSource(
        user_id=test_user.id,
        name="JSONB Test",
        source_type="rest_api",
        configuration=configuration,
    )

    db_session.add(source)
    db_session.flush()
    db_session.refresh(source)

    assert source.configuration == configuration

    assert (
        source.configuration["polling_interval"] == 60
    )


def test_default_values(db_session, test_user):

    source = DataSource(
        user_id=test_user.id,
        name="Default Values Test",
        source_type="csv",
    )

    db_session.add(source)
    db_session.flush()

    assert source.is_active is True
    assert source.configuration == {}
    assert source.description is None


def test_timestamps(db_session, test_user):

    source = DataSource(
        user_id=test_user.id,
        name="Timestamp Test",
        source_type="json",
    )

    db_session.add(source)
    db_session.flush()
    db_session.refresh(source)

    assert source.created_at is not None
    assert source.updated_at is not None

    assert source.created_at.tzinfo is not None
    assert source.updated_at.tzinfo is not None


def test_invalid_user_foreign_key(db_session):

    source = DataSource(
        user_id=uuid.uuid4(),
        name="Invalid User Test",
        source_type="csv",
    )

    db_session.add(source)

    with pytest.raises(IntegrityError):
        db_session.flush()

    db_session.rollback()


def test_multiple_data_sources(db_session, test_user):

    sources = [
        DataSource(
            user_id=test_user.id,
            name="Source One",
            source_type="csv",
        ),
        DataSource(
            user_id=test_user.id,
            name="Source Two",
            source_type="rest_api",
        ),
    ]

    db_session.add_all(sources)
    db_session.flush()

    result = db_session.scalars(
        select(DataSource).where(
            DataSource.user_id == test_user.id
        )
    ).all()

    assert len(result) == 2


def test_cascade_delete(db_session, test_user):

    source = DataSource(
        user_id=test_user.id,
        name="Cascade Test",
        source_type="csv",
    )

    db_session.add(source)
    db_session.flush()

    source_id = source.id

    db_session.delete(test_user)
    db_session.flush()

    db_session.expire_all()

    result = db_session.scalar(
        select(DataSource).where(
            DataSource.id == source_id
        )
    )

    assert result is None