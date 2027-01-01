
"""
Integration tests for source type and payload hash
database constraints.
"""

import uuid

import pytest

from sqlalchemy.exc import IntegrityError

from app.models.user import User
from app.models.data_source import DataSource
from app.models.dataset import Dataset
from app.models.data_record import DataRecord


VALID_SOURCE_TYPES = [
    "rest_api",
    "database",
    "csv",
    "json",
    "webhook",
    "stream",
    "manual",
]


INVALID_SOURCE_TYPES = [
    "",
    " ",
    "api",
    "unknown",
    "REST_API",
    "CSV",
    " rest_api",
    "rest_api ",
]


VALID_HASHES = [
    None,
    "a" * 64,
    "0" * 64,
    "f" * 64,
    "0123456789abcdef" * 4,
]


INVALID_HASHES = [
    "",
    " ",
    "a" * 63,
    "A" * 64,
    "g" * 64,
    "z" * 64,
    "a" * 63 + " ",
    " " + "a" * 63,
    "a" * 63 + "\n",
    "a" * 63 + "-",
]


@pytest.fixture
def constraint_user(db_session):

    user = User(
        full_name="Constraint Test User",
        email=f"{uuid.uuid4().hex}@example.com",
        hashed_password="test-placeholder-hash",
    )

    db_session.add(user)
    db_session.flush()

    return user


@pytest.fixture
def constraint_dataset(
    db_session,
    constraint_user,
):

    source = DataSource(
        user_id=constraint_user.id,
        name="Constraint Test Source",
        source_type="manual",
    )

    db_session.add(source)
    db_session.flush()

    dataset = Dataset(
        data_source_id=source.id,
        name="Constraint Test Dataset",
    )

    db_session.add(dataset)
    db_session.flush()

    return dataset


class TestSourceTypeConstraint:

    @pytest.mark.parametrize(
        "source_type",
        VALID_SOURCE_TYPES,
    )
    def test_valid_source_type(
        self,
        db_session,
        constraint_user,
        source_type,
    ):

        source = DataSource(
            user_id=constraint_user.id,
            name="Valid Source",
            source_type=source_type,
        )

        db_session.add(source)
        db_session.flush()

        assert source.id is not None
        assert source.source_type == source_type

    @pytest.mark.parametrize(
        "source_type",
        INVALID_SOURCE_TYPES,
    )
    def test_invalid_source_type(
        self,
        db_session,
        constraint_user,
        source_type,
    ):

        with pytest.raises(IntegrityError) as exc:

            with db_session.begin_nested():

                source = DataSource(
                    user_id=constraint_user.id,
                    name="Invalid Source",
                    source_type=source_type,
                )

                db_session.add(source)
                db_session.flush()

        assert (
            exc.value.orig.diag.constraint_name
            == "ck_data_sources_source_type"
        )

        assert exc.value.orig.sqlstate == "23514"


class TestPayloadHashConstraint:

    @pytest.mark.parametrize(
        "payload_hash",
        VALID_HASHES,
    )
    def test_valid_payload_hash(
        self,
        db_session,
        constraint_dataset,
        payload_hash,
    ):

        record = DataRecord(
            dataset_id=constraint_dataset.id,
            payload={"value": 100},
            payload_hash=payload_hash,
        )

        db_session.add(record)
        db_session.flush()

        assert record.id is not None
        assert record.payload_hash == payload_hash

    @pytest.mark.parametrize(
        "payload_hash",
        INVALID_HASHES,
    )
    def test_invalid_payload_hash(
        self,
        db_session,
        constraint_dataset,
        payload_hash,
    ):

        with pytest.raises(IntegrityError) as exc:

            with db_session.begin_nested():

                record = DataRecord(
                    dataset_id=constraint_dataset.id,
                    payload={"value": 100},
                    payload_hash=payload_hash,
                )

                db_session.add(record)
                db_session.flush()

        assert (
            exc.value.orig.diag.constraint_name
            == "ck_data_records_payload_hash"
        )

        assert exc.value.orig.sqlstate == "23514"
