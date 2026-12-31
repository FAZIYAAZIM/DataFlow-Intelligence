
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.user import User
from app.models.data_source import DataSource
from app.models.dataset import Dataset
from app.models.data_record import DataRecord
from app.models.anomaly import Anomaly


# ==================================================
# Helper functions
# ==================================================


def create_dataset(db_session):
    """Create a user, data source and dataset."""

    user = User(
        full_name="Anomaly Test User",
        email=f"anomaly-{uuid.uuid4()}@example.com",
        hashed_password="test_hashed_password",
    )

    db_session.add(user)
    db_session.flush()

    data_source = DataSource(
        user_id=user.id,
        name="Anomaly Test Source",
        source_type="rest_api",
    )

    db_session.add(data_source)
    db_session.flush()

    dataset = Dataset(
        data_source_id=data_source.id,
        name="Anomaly Test Dataset",
    )

    db_session.add(dataset)
    db_session.flush()

    return user, data_source, dataset


def create_record(db_session, dataset_id):
    """Create a data record."""

    record = DataRecord(
        dataset_id=dataset_id,
        payload={
            "revenue": 28000,
            "transaction_count": 15,
        },
    )

    db_session.add(record)
    db_session.flush()

    return record


def create_anomaly(db_session, dataset_id, **kwargs):
    """Create an anomaly with customizable attributes."""

    values = {
        "dataset_id": dataset_id,
        "anomaly_type": "point",
        "algorithm": "isolation_forest",
        "anomaly_score": 0.92,
        "severity": "critical",
        "title": "Unusual revenue detected",
    }

    values.update(kwargs)

    anomaly = Anomaly(**values)

    db_session.add(anomaly)
    db_session.flush()

    return anomaly


# ==================================================
# 1. Anomaly creation
# ==================================================


def test_create_anomaly(db_session):

    _, _, dataset = create_dataset(db_session)

    record = create_record(db_session, dataset.id)

    anomaly = create_anomaly(
        db_session,
        dataset.id,
        data_record_id=record.id,
    )

    assert anomaly.id is not None
    assert anomaly.dataset_id == dataset.id
    assert anomaly.data_record_id == record.id
    assert anomaly.anomaly_score == 0.92
    assert anomaly.severity == "critical"
    assert anomaly.algorithm == "isolation_forest"


# ==================================================
# 2. Default values
# ==================================================


def test_anomaly_default_values(db_session):

    _, _, dataset = create_dataset(db_session)

    anomaly = create_anomaly(db_session, dataset.id)

    db_session.refresh(anomaly)

    assert anomaly.status == "open"
    assert anomaly.details == {}
    assert anomaly.data_record_id is None
    assert anomaly.acknowledged_at is None
    assert anomaly.resolved_at is None
    assert anomaly.detected_at is not None
    assert anomaly.created_at is not None
    assert anomaly.updated_at is not None


# ==================================================
# 3. JSONB storage
# ==================================================


def test_anomaly_jsonb_details(db_session):

    _, _, dataset = create_dataset(db_session)

    details = {
        "expected_value": 4500,
        "actual_value": 28000,
        "features": ["revenue", "transaction_count"],
        "statistics": {
            "mean": 4600,
            "standard_deviation": 350,
        },
    }

    anomaly = create_anomaly(
        db_session,
        dataset.id,
        details=details,
    )

    db_session.refresh(anomaly)

    assert anomaly.details == details
    assert anomaly.details["actual_value"] == 28000
    assert anomaly.details["statistics"]["mean"] == 4600


# ==================================================
# 4-5. Valid anomaly score boundaries
# ==================================================


@pytest.mark.parametrize("score", [0.0, 1.0])
def test_valid_anomaly_score_boundaries(db_session, score):

    _, _, dataset = create_dataset(db_session)

    anomaly = create_anomaly(
        db_session,
        dataset.id,
        anomaly_score=score,
    )

    assert anomaly.anomaly_score == score


# ==================================================
# 6-7. Invalid anomaly scores
# ==================================================


@pytest.mark.parametrize("score", [-0.01, 1.01])
def test_invalid_anomaly_score(db_session, score):

    _, _, dataset = create_dataset(db_session)

    with pytest.raises(IntegrityError) as exc:
        create_anomaly(
            db_session,
            dataset.id,
            anomaly_score=score,
        )

    assert (
        exc.value.orig.diag.constraint_name
        == "ck_anomalies_score_range"
    )

    db_session.rollback()


# ==================================================
# 8. Invalid severity
# ==================================================


def test_invalid_anomaly_severity(db_session):

    _, _, dataset = create_dataset(db_session)

    with pytest.raises(IntegrityError) as exc:
        create_anomaly(
            db_session,
            dataset.id,
            severity="extreme",
        )

    assert (
        exc.value.orig.diag.constraint_name
        == "ck_anomalies_severity"
    )

    db_session.rollback()


# ==================================================
# 9. Invalid status
# ==================================================


def test_invalid_anomaly_status(db_session):

    _, _, dataset = create_dataset(db_session)

    with pytest.raises(IntegrityError) as exc:
        create_anomaly(
            db_session,
            dataset.id,
            status="unknown",
        )

    assert (
        exc.value.orig.diag.constraint_name
        == "ck_anomalies_status"
    )

    db_session.rollback()


# ==================================================
# 10. Dataset-level anomaly
# ==================================================


def test_dataset_level_anomaly(db_session):

    _, _, dataset = create_dataset(db_session)

    anomaly = create_anomaly(
        db_session,
        dataset.id,
        anomaly_type="distribution_shift",
        data_record_id=None,
    )

    assert anomaly.id is not None
    assert anomaly.dataset_id == dataset.id
    assert anomaly.data_record_id is None


# ==================================================
# 11. Cross-dataset reference rejection
# ==================================================


def test_cross_dataset_record_rejected(db_session):

    _, _, dataset_a = create_dataset(db_session)
    _, _, dataset_b = create_dataset(db_session)

    record_b = create_record(db_session, dataset_b.id)

    with pytest.raises(IntegrityError) as exc:
        create_anomaly(
            db_session,
            dataset_a.id,
            data_record_id=record_b.id,
        )

    assert (
        exc.value.orig.diag.constraint_name
        == "fk_anomalies_dataset_record"
    )

    assert exc.value.orig.sqlstate == "23503"

    db_session.rollback()


# ==================================================
# 12. Invalid dataset foreign key
# ==================================================


def test_invalid_dataset_foreign_key(db_session):

    with pytest.raises(IntegrityError) as exc:
        create_anomaly(
            db_session,
            uuid.uuid4(),
        )

    assert exc.value.orig.sqlstate == "23503"

    db_session.rollback()


# ==================================================
# 13. Preserve anomaly after record deletion
# ==================================================


def test_anomaly_preserved_after_record_deletion(db_session):

    _, _, dataset = create_dataset(db_session)

    record = create_record(db_session, dataset.id)

    anomaly = create_anomaly(
        db_session,
        dataset.id,
        data_record_id=record.id,
    )

    anomaly_id = anomaly.id
    dataset_id = dataset.id

    db_session.delete(record)
    db_session.flush()
    db_session.expire_all()

    result = db_session.get(Anomaly, anomaly_id)

    assert result is not None
    assert result.dataset_id == dataset_id
    assert result.data_record_id is None


# ==================================================
# 14. Dataset cascade deletion
# ==================================================


def test_dataset_cascade_deletes_anomalies(db_session):

    _, _, dataset = create_dataset(db_session)

    record = create_record(db_session, dataset.id)

    anomaly = create_anomaly(
        db_session,
        dataset.id,
        data_record_id=record.id,
    )

    dataset_anomaly = create_anomaly(
        db_session,
        dataset.id,
    )

    anomaly_ids = [anomaly.id, dataset_anomaly.id]

    db_session.delete(dataset)
    db_session.flush()
    db_session.expire_all()

    result = db_session.scalars(
        select(Anomaly).where(
            Anomaly.id.in_(anomaly_ids)
        )
    ).all()

    assert result == []


# ==================================================
# 15. Multi-level cascade deletion
# ==================================================


def test_user_cascade_deletes_anomalies(db_session):

    user, _, dataset = create_dataset(db_session)

    record = create_record(db_session, dataset.id)

    anomaly = create_anomaly(
        db_session,
        dataset.id,
        data_record_id=record.id,
    )

    anomaly_id = anomaly.id

    db_session.delete(user)
    db_session.flush()
    db_session.expire_all()

    result = db_session.scalar(
        select(Anomaly).where(
            Anomaly.id == anomaly_id
        )
    )

    assert result is None


# ==================================================
# 16. Severity filtering
# ==================================================


def test_filter_anomalies_by_severity(db_session):

    _, _, dataset = create_dataset(db_session)

    create_anomaly(
        db_session,
        dataset.id,
        severity="low",
        anomaly_score=0.15,
    )

    create_anomaly(
        db_session,
        dataset.id,
        severity="high",
        anomaly_score=0.65,
    )

    critical = create_anomaly(
        db_session,
        dataset.id,
        severity="critical",
        anomaly_score=0.95,
    )

    results = db_session.scalars(
        select(Anomaly).where(
            Anomaly.dataset_id == dataset.id,
            Anomaly.severity == "critical",
        )
    ).all()

    assert len(results) == 1
    assert results[0].id == critical.id


# ==================================================
# 17. Status filtering
# ==================================================


def test_filter_anomalies_by_status(db_session):

    _, _, dataset = create_dataset(db_session)

    open_anomaly = create_anomaly(
        db_session,
        dataset.id,
        status="open",
    )

    create_anomaly(
        db_session,
        dataset.id,
        status="resolved",
    )

    results = db_session.scalars(
        select(Anomaly).where(
            Anomaly.dataset_id == dataset.id,
            Anomaly.status == "open",
        )
    ).all()

    assert len(results) == 1
    assert results[0].id == open_anomaly.id


# ==================================================
# 18. Detection timestamp filtering
# ==================================================


def test_filter_anomalies_by_detected_at(db_session):

    _, _, dataset = create_dataset(db_session)

    now = datetime.now(timezone.utc)

    create_anomaly(
        db_session,
        dataset.id,
        detected_at=now - timedelta(days=2),
    )

    recent = create_anomaly(
        db_session,
        dataset.id,
        detected_at=now - timedelta(minutes=10),
    )

    results = db_session.scalars(
        select(Anomaly).where(
            Anomaly.dataset_id == dataset.id,
            Anomaly.detected_at >= now - timedelta(hours=1),
        )
    ).all()

    assert len(results) == 1
    assert results[0].id == recent.id


# ==================================================
# 19. Lifecycle timestamps
# ==================================================


def test_anomaly_lifecycle_timestamps(db_session):

    _, _, dataset = create_dataset(db_session)

    anomaly = create_anomaly(db_session, dataset.id)

    acknowledged_at = datetime.now(timezone.utc)

    anomaly.status = "acknowledged"
    anomaly.acknowledged_at = acknowledged_at

    db_session.flush()
    db_session.refresh(anomaly)

    assert anomaly.status == "acknowledged"
    assert anomaly.acknowledged_at == acknowledged_at

    resolved_at = datetime.now(timezone.utc)

    anomaly.status = "resolved"
    anomaly.resolved_at = resolved_at

    db_session.flush()
    db_session.refresh(anomaly)

    assert anomaly.status == "resolved"
    assert anomaly.resolved_at == resolved_at
    assert anomaly.resolved_at >= anomaly.acknowledged_at
