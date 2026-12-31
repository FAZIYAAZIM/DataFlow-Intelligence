
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.models.user import User
from app.models.data_source import DataSource
from app.models.dataset import Dataset
from app.models.prediction import Prediction


# ============================================================
# Test helpers
# ============================================================


def create_user(db_session):
    user = User(
        full_name="Prediction Test User",
        email=f"prediction-{uuid.uuid4().hex}@example.com",
        hashed_password="test-password-hash",
    )

    db_session.add(user)
    db_session.flush()

    return user


def create_data_source(db_session, user_id):
    source = DataSource(
        user_id=user_id,
        name=f"Prediction Source {uuid.uuid4().hex}",
        source_type="rest_api",
    )

    db_session.add(source)
    db_session.flush()

    return source


def create_dataset(db_session, data_source_id):
    dataset = Dataset(
        data_source_id=data_source_id,
        name=f"Prediction Dataset {uuid.uuid4().hex}",
    )

    db_session.add(dataset)
    db_session.flush()

    return dataset


@pytest.fixture
def prediction_dataset(db_session):
    user = create_user(db_session)

    source = create_data_source(
        db_session,
        user.id,
    )

    return create_dataset(
        db_session,
        source.id,
    )


def create_prediction(db_session, dataset, **kwargs):
    values = {
        "dataset_id": dataset.id,
        "prediction_type": "forecasting",
        "target_field": "monthly_revenue",
        "model_name": "Revenue Forecast Model",
        "model_version": "1.0.0",
        "algorithm": "linear_regression",
    }

    values.update(kwargs)

    prediction = Prediction(**values)

    db_session.add(prediction)
    db_session.flush()

    return prediction


def completed_values():
    now = datetime.now(timezone.utc)

    return {
        "status": "completed",
        "created_at": now - timedelta(minutes=5),
        "generated_at": now,
        "prediction_result": {
            "predicted_value": 113000,
        },
    }


def evaluated_values():
    values = completed_values()

    values.update(
        {
            "status": "evaluated",
            "actual_result": {
                "actual_value": 110000,
            },
            "evaluated_at": (
                values["generated_at"]
                + timedelta(minutes=1)
            ),
        }
    )

    return values


def assert_constraint_violation(
    db_session,
    dataset,
    constraint_name,
    **kwargs,
):
    with pytest.raises(IntegrityError) as exc:
        create_prediction(
            db_session,
            dataset,
            **kwargs,
        )

    actual_sqlstate = exc.value.orig.sqlstate
    actual_constraint = (
        exc.value.orig.diag.constraint_name
    )

    db_session.rollback()

    assert actual_sqlstate == "23514"

    if isinstance(constraint_name, str):
        expected_constraints = (constraint_name,)
    else:
        expected_constraints = tuple(constraint_name)

    assert actual_constraint in expected_constraints, (
        f"Expected one of {expected_constraints}, "
        f"but PostgreSQL reported {actual_constraint}"
    )


# ============================================================
# Basic persistence
# ============================================================


def test_create_prediction(
    db_session,
    prediction_dataset,
):
    prediction = create_prediction(
        db_session,
        prediction_dataset,
    )

    assert isinstance(prediction.id, uuid.UUID)
    assert prediction.dataset_id == prediction_dataset.id
    assert prediction.prediction_type == "forecasting"
    assert prediction.target_field == "monthly_revenue"
    assert prediction.model_name == "Revenue Forecast Model"
    assert prediction.model_version == "1.0.0"
    assert prediction.algorithm == "linear_regression"


def test_prediction_retrieval(
    db_session,
    prediction_dataset,
):
    prediction = create_prediction(
        db_session,
        prediction_dataset,
    )

    prediction_id = prediction.id

    db_session.expunge(prediction)

    retrieved = db_session.get(
        Prediction,
        prediction_id,
    )

    assert retrieved is not None
    assert retrieved.id == prediction_id
    assert retrieved.status == "pending"


def test_prediction_update(
    db_session,
    prediction_dataset,
):
    prediction = create_prediction(
        db_session,
        prediction_dataset,
    )

    prediction.status = "running"
    prediction.model_version = "2.0.0"

    db_session.flush()
    db_session.refresh(prediction)

    assert prediction.status == "running"
    assert prediction.model_version == "2.0.0"


def test_prediction_defaults(
    db_session,
    prediction_dataset,
):
    prediction = create_prediction(
        db_session,
        prediction_dataset,
    )

    assert prediction.status == "pending"

    assert prediction.input_data == {}
    assert prediction.metrics == {}
    assert prediction.model_parameters == {}
    assert prediction.metadata_info == {}

    assert prediction.prediction_result is None
    assert prediction.actual_result is None
    assert prediction.confidence_score is None
    assert prediction.duration_ms is None
    assert prediction.error_message is None
    assert prediction.prediction_timestamp is None
    assert prediction.generated_at is None
    assert prediction.evaluated_at is None

    assert prediction.created_at is not None
    assert prediction.updated_at is not None


def test_timezone_aware_timestamps(
    db_session,
    prediction_dataset,
):
    prediction = create_prediction(
        db_session,
        prediction_dataset,
    )

    db_session.refresh(prediction)

    assert prediction.created_at.utcoffset() is not None
    assert prediction.updated_at.utcoffset() is not None


def test_jsonb_persistence(
    db_session,
    prediction_dataset,
):
    values = completed_values()

    values.update(
        {
            "input_data": {
                "historical_revenue": [
                    95000,
                    102000,
                    108000,
                ],
                "features": {
                    "month": 12,
                    "promotion": True,
                },
            },
            "model_parameters": {
                "fit_intercept": True,
            },
            "metadata_info": {
                "source": "sales_dataset",
            },
            "metrics": {
                "mae": 3000,
                "r2": 0.92,
            },
        }
    )

    prediction = create_prediction(
        db_session,
        prediction_dataset,
        **values,
    )

    db_session.refresh(prediction)

    assert prediction.input_data == values["input_data"]
    assert prediction.prediction_result == values["prediction_result"]
    assert prediction.model_parameters == values["model_parameters"]
    assert prediction.metadata_info == values["metadata_info"]
    assert prediction.metrics == values["metrics"]


def test_independent_json_defaults(
    db_session,
    prediction_dataset,
):
    first = create_prediction(
        db_session,
        prediction_dataset,
    )

    second = create_prediction(
        db_session,
        prediction_dataset,
    )

    first.input_data["example"] = 100

    assert second.input_data == {}


# ============================================================
# Prediction type validation
# ============================================================


@pytest.mark.parametrize(
    "prediction_type",
    [
        "forecasting",
        "classification",
        "regression",
        "anomaly_risk",
        "trend_prediction",
    ],
)
def test_valid_prediction_types(
    db_session,
    prediction_dataset,
    prediction_type,
):
    prediction = create_prediction(
        db_session,
        prediction_dataset,
        prediction_type=prediction_type,
    )

    assert prediction.prediction_type == prediction_type


@pytest.mark.parametrize(
    "prediction_type",
    [
        "unsupported",
        "",
        "FORECASTING",
    ],
)
def test_invalid_prediction_types(
    db_session,
    prediction_dataset,
    prediction_type,
):
    assert_constraint_violation(
        db_session,
        prediction_dataset,
        "ck_predictions_type",
        prediction_type=prediction_type,
    )


# ============================================================
# Lifecycle status validation
# ============================================================


@pytest.mark.parametrize(
    "status",
    [
        "pending",
        "running",
        "completed",
        "failed",
        "evaluated",
    ],
)
def test_valid_prediction_statuses(
    db_session,
    prediction_dataset,
    status,
):
    values = {"status": status}

    if status == "completed":
        values = completed_values()

    elif status == "evaluated":
        values = evaluated_values()

    elif status == "failed":
        values["error_message"] = "Inference failed"

    prediction = create_prediction(
        db_session,
        prediction_dataset,
        **values,
    )

    assert prediction.status == status


@pytest.mark.parametrize(
    "status",
    [
        "unknown",
        "",
        "COMPLETED",
    ],
)
def test_invalid_prediction_statuses(
    db_session,
    prediction_dataset,
    status,
):
    assert_constraint_violation(
        db_session,
        prediction_dataset,
        "ck_predictions_status",
        status=status,
    )


# ============================================================
# Confidence score validation
# ============================================================


@pytest.mark.parametrize(
    "confidence_score",
    [
        None,
        0.0,
        0.25,
        0.5,
        0.87,
        1.0,
    ],
)
def test_valid_confidence_scores(
    db_session,
    prediction_dataset,
    confidence_score,
):
    prediction = create_prediction(
        db_session,
        prediction_dataset,
        confidence_score=confidence_score,
    )

    assert prediction.confidence_score == confidence_score


@pytest.mark.parametrize(
    "confidence_score",
    [
        -0.01,
        1.01,
        float("nan"),
        float("inf"),
        float("-inf"),
    ],
)
def test_invalid_confidence_scores(
    db_session,
    prediction_dataset,
    confidence_score,
):
    assert_constraint_violation(
        db_session,
        prediction_dataset,
        "ck_predictions_confidence",
        confidence_score=confidence_score,
    )


# ============================================================
# Duration validation
# ============================================================


@pytest.mark.parametrize(
    "duration_ms",
    [
        None,
        0,
        100,
        5000,
        10_000_000_000,
    ],
)
def test_valid_duration(
    db_session,
    prediction_dataset,
    duration_ms,
):
    prediction = create_prediction(
        db_session,
        prediction_dataset,
        duration_ms=duration_ms,
    )

    assert prediction.duration_ms == duration_ms


@pytest.mark.parametrize(
    "duration_ms",
    [-1, -1000],
)
def test_invalid_duration(
    db_session,
    prediction_dataset,
    duration_ms,
):
    assert_constraint_violation(
        db_session,
        prediction_dataset,
        "ck_predictions_duration",
        duration_ms=duration_ms,
    )


# ============================================================
# Required textual field validation
# ============================================================


@pytest.mark.parametrize(
    "field,constraint",
    [
        (
            "target_field",
            "ck_predictions_target_not_empty",
        ),
        (
            "model_name",
            "ck_predictions_model_name_not_empty",
        ),
        (
            "model_version",
            "ck_predictions_model_version_not_empty",
        ),
        (
            "algorithm",
            "ck_predictions_algorithm_not_empty",
        ),
    ],
)
@pytest.mark.parametrize(
    "value",
    ["", "   "],
)
def test_blank_required_text_fields(
    db_session,
    prediction_dataset,
    field,
    constraint,
    value,
):
    assert_constraint_violation(
        db_session,
        prediction_dataset,
        constraint,
        **{field: value},
    )


# ============================================================
# JSONB structure validation
# ============================================================


@pytest.mark.parametrize(
    "field,constraint",
    [
        (
            "input_data",
            "ck_predictions_input_object",
        ),
        (
            "prediction_result",
            "ck_predictions_result_object",
        ),
        (
            "actual_result",
            "ck_predictions_actual_object",
        ),
        (
            "metrics",
            "ck_predictions_metrics_object",
        ),
        (
            "model_parameters",
            "ck_predictions_parameters_object",
        ),
        (
            "metadata_info",
            "ck_predictions_metadata_object",
        ),
    ],
)
@pytest.mark.parametrize(
    "value",
    [
        [],
        [1, 2, 3],
        "invalid",
        123,
        True,
    ],
)
def test_invalid_jsonb_structures(
    db_session,
    prediction_dataset,
    field,
    constraint,
    value,
):
    assert_constraint_violation(
        db_session,
        prediction_dataset,
        constraint,
        **{field: value},
    )


@pytest.mark.parametrize(
    "field,constraint",
    [
        (
            "input_data",
            "ck_predictions_input_object",
        ),
        (
            "metrics",
            "ck_predictions_metrics_object",
        ),
        (
            "model_parameters",
            "ck_predictions_parameters_object",
        ),
        (
            "metadata_info",
            "ck_predictions_metadata_object",
        ),
    ],
)
def test_invalid_required_json_null(
    db_session,
    prediction_dataset,
    field,
    constraint,
):
    assert_constraint_violation(
        db_session,
        prediction_dataset,
        constraint,
        **{field: None},
    )


def test_nullable_prediction_results(
    db_session,
    prediction_dataset,
):
    prediction = create_prediction(
        db_session,
        prediction_dataset,
        prediction_result=None,
        actual_result=None,
    )

    db_session.refresh(prediction)

    assert prediction.prediction_result is None
    assert prediction.actual_result is None


# ============================================================
# Completed prediction requirements
# ============================================================


def test_completed_prediction(
    db_session,
    prediction_dataset,
):
    prediction = create_prediction(
        db_session,
        prediction_dataset,
        **completed_values(),
    )

    assert prediction.status == "completed"
    assert prediction.generated_at is not None

    assert prediction.prediction_result == {
        "predicted_value": 113000,
    }


def test_completed_requires_result(
    db_session,
    prediction_dataset,
):
    values = completed_values()
    values["prediction_result"] = None

    assert_constraint_violation(
        db_session,
        prediction_dataset,
        "ck_predictions_completed_result",
        **values,
    )


def test_completed_requires_generated_at(
    db_session,
    prediction_dataset,
):
    values = completed_values()
    values["generated_at"] = None

    assert_constraint_violation(
        db_session,
        prediction_dataset,
        "ck_predictions_completed_generated",
        **values,
    )


def test_completed_requires_result_and_timestamp(
    db_session,
    prediction_dataset,
):
    assert_constraint_violation(
        db_session,
        prediction_dataset,
        (
            "ck_predictions_completed_result",
            "ck_predictions_completed_generated",
        ),
        status="completed",
    )


# ============================================================
# Failed prediction requirements
# ============================================================


def test_failed_prediction(
    db_session,
    prediction_dataset,
):
    prediction = create_prediction(
        db_session,
        prediction_dataset,
        status="failed",
        error_message="Model inference failed",
    )

    assert prediction.status == "failed"
    assert prediction.error_message == "Model inference failed"


@pytest.mark.parametrize(
    "error_message",
    [None, "", "   "],
)
def test_failed_requires_error_message(
    db_session,
    prediction_dataset,
    error_message,
):
    assert_constraint_violation(
        db_session,
        prediction_dataset,
        "ck_predictions_failed_error",
        status="failed",
        error_message=error_message,
    )


# ============================================================
# Evaluated prediction requirements
# ============================================================


def test_evaluated_prediction(
    db_session,
    prediction_dataset,
):
    values = evaluated_values()

    values["metrics"] = {
        "absolute_error": 3000,
        "absolute_percentage_error": 2.7273,
    }

    prediction = create_prediction(
        db_session,
        prediction_dataset,
        **values,
    )

    assert prediction.status == "evaluated"

    assert prediction.actual_result == {
        "actual_value": 110000,
    }

    assert prediction.evaluated_at is not None
    assert prediction.metrics["absolute_error"] == 3000


def test_evaluated_requires_actual_result(
    db_session,
    prediction_dataset,
):
    values = evaluated_values()
    values["actual_result"] = None

    assert_constraint_violation(
        db_session,
        prediction_dataset,
        "ck_predictions_evaluated_actual",
        **values,
    )


def test_evaluated_requires_timestamp(
    db_session,
    prediction_dataset,
):
    values = evaluated_values()
    values["evaluated_at"] = None

    assert_constraint_violation(
        db_session,
        prediction_dataset,
        "ck_predictions_evaluated_timestamp",
        **values,
    )


def test_evaluated_requires_prediction_result(
    db_session,
    prediction_dataset,
):
    values = evaluated_values()
    values["prediction_result"] = None

    assert_constraint_violation(
        db_session,
        prediction_dataset,
        "ck_predictions_completed_result",
        **values,
    )


# ============================================================
# Timestamp consistency
# ============================================================


def test_generation_before_creation_rejected(
    db_session,
    prediction_dataset,
):
    values = completed_values()

    values["generated_at"] = (
        values["created_at"]
        - timedelta(seconds=1)
    )

    assert_constraint_violation(
        db_session,
        prediction_dataset,
        "ck_predictions_generation_time",
        **values,
    )


def test_evaluation_before_generation_rejected(
    db_session,
    prediction_dataset,
):
    values = evaluated_values()

    values["evaluated_at"] = (
        values["generated_at"]
        - timedelta(seconds=1)
    )

    assert_constraint_violation(
        db_session,
        prediction_dataset,
        "ck_predictions_evaluation_time",
        **values,
    )


def test_evaluation_without_generation_rejected(
    db_session,
    prediction_dataset,
):
    assert_constraint_violation(
        db_session,
        prediction_dataset,
        "ck_predictions_evaluation_time",
        evaluated_at=datetime.now(timezone.utc),
    )


def test_equal_generation_and_evaluation_time(
    db_session,
    prediction_dataset,
):
    values = evaluated_values()

    values["evaluated_at"] = values["generated_at"]

    prediction = create_prediction(
        db_session,
        prediction_dataset,
        **values,
    )

    assert prediction.evaluated_at == prediction.generated_at


def test_future_prediction_timestamp(
    db_session,
    prediction_dataset,
):
    target_time = (
        datetime.now(timezone.utc)
        + timedelta(days=30)
    )

    prediction = create_prediction(
        db_session,
        prediction_dataset,
        prediction_timestamp=target_time,
    )

    db_session.refresh(prediction)

    assert prediction.prediction_timestamp == target_time


# ============================================================
# Lifecycle updates
# ============================================================


def test_prediction_lifecycle(
    db_session,
    prediction_dataset,
):
    prediction = create_prediction(
        db_session,
        prediction_dataset,
    )

    assert prediction.status == "pending"

    prediction.status = "running"
    db_session.flush()

    assert prediction.status == "running"

    prediction.status = "completed"

    prediction.prediction_result = {
        "predicted_value": 113000,
    }

    prediction.generated_at = (
        prediction.created_at
        + timedelta(seconds=10)
    )

    db_session.flush()

    assert prediction.status == "completed"

    prediction.status = "evaluated"

    prediction.actual_result = {
        "actual_value": 110000,
    }

    prediction.evaluated_at = (
        prediction.generated_at
        + timedelta(minutes=1)
    )

    prediction.metrics = {
        "absolute_error": 3000,
    }

    db_session.flush()
    db_session.refresh(prediction)

    assert prediction.status == "evaluated"
    assert prediction.metrics["absolute_error"] == 3000


def test_invalid_lifecycle_update_rejected(
    db_session,
    prediction_dataset,
):
    prediction = create_prediction(
        db_session,
        prediction_dataset,
    )

    prediction.status = "completed"

    with pytest.raises(IntegrityError) as exc:
        db_session.flush()

    sqlstate = exc.value.orig.sqlstate
    constraint = exc.value.orig.diag.constraint_name

    db_session.rollback()

    assert sqlstate == "23514"

    assert constraint in (
        "ck_predictions_completed_result",
        "ck_predictions_completed_generated",
    )


# ============================================================
# Foreign key integrity
# ============================================================


def test_invalid_dataset_reference(
    db_session,
    prediction_dataset,
):
    with pytest.raises(IntegrityError) as exc:
        create_prediction(
            db_session,
            prediction_dataset,
            dataset_id=uuid.uuid4(),
        )

    sqlstate = exc.value.orig.sqlstate
    constraint = exc.value.orig.diag.constraint_name

    db_session.rollback()

    assert sqlstate == "23503"
    assert constraint == "predictions_dataset_id_fkey"


# ============================================================
# Cascade deletion
# ============================================================


@pytest.mark.parametrize(
    "parent_model",
    [
        Dataset,
        DataSource,
        User,
    ],
)
def test_prediction_cascade_deletion(
    db_session,
    parent_model,
):
    user = create_user(db_session)

    source = create_data_source(
        db_session,
        user.id,
    )

    dataset = create_dataset(
        db_session,
        source.id,
    )

    first = create_prediction(
        db_session,
        dataset,
    )

    second = create_prediction(
        db_session,
        dataset,
    )

    prediction_ids = [first.id, second.id]

    parent_ids = {
        Dataset: dataset.id,
        DataSource: source.id,
        User: user.id,
    }

    db_session.execute(
        delete(parent_model).where(
            parent_model.id == parent_ids[parent_model]
        )
    )

    db_session.flush()
    db_session.expire_all()

    remaining = db_session.scalars(
        select(Prediction.id).where(
            Prediction.id.in_(prediction_ids)
        )
    ).all()

    assert remaining == []


# ============================================================
# Query and filtering operations
# ============================================================


def test_filter_predictions_by_dataset(
    db_session,
    prediction_dataset,
):
    other_dataset = create_dataset(
        db_session,
        prediction_dataset.data_source_id,
    )

    first = create_prediction(
        db_session,
        prediction_dataset,
    )

    second = create_prediction(
        db_session,
        prediction_dataset,
    )

    create_prediction(
        db_session,
        other_dataset,
    )

    results = db_session.scalars(
        select(Prediction).where(
            Prediction.dataset_id == prediction_dataset.id
        )
    ).all()

    assert {p.id for p in results} == {
        first.id,
        second.id,
    }


def test_filter_predictions_by_status(
    db_session,
    prediction_dataset,
):
    create_prediction(
        db_session,
        prediction_dataset,
        status="pending",
    )

    running = create_prediction(
        db_session,
        prediction_dataset,
        status="running",
    )

    results = db_session.scalars(
        select(Prediction).where(
            Prediction.dataset_id == prediction_dataset.id,
            Prediction.status == "running",
        )
    ).all()

    assert len(results) == 1
    assert results[0].id == running.id


def test_filter_predictions_by_type(
    db_session,
    prediction_dataset,
):
    create_prediction(
        db_session,
        prediction_dataset,
        prediction_type="forecasting",
    )

    classification = create_prediction(
        db_session,
        prediction_dataset,
        prediction_type="classification",
    )

    results = db_session.scalars(
        select(Prediction).where(
            Prediction.dataset_id == prediction_dataset.id,
            Prediction.prediction_type == "classification",
        )
    ).all()

    assert len(results) == 1
    assert results[0].id == classification.id


def test_filter_predictions_by_target_time(
    db_session,
    prediction_dataset,
):
    now = datetime.now(timezone.utc)

    create_prediction(
        db_session,
        prediction_dataset,
        prediction_timestamp=now + timedelta(days=1),
    )

    future = create_prediction(
        db_session,
        prediction_dataset,
        prediction_timestamp=now + timedelta(days=30),
    )

    results = db_session.scalars(
        select(Prediction).where(
            Prediction.dataset_id == prediction_dataset.id,
            Prediction.target_field == "monthly_revenue",
            Prediction.prediction_timestamp >= (
                now + timedelta(days=7)
            ),
        )
    ).all()

    assert len(results) == 1
    assert results[0].id == future.id


def test_order_predictions_by_creation_time(
    db_session,
    prediction_dataset,
):
    now = datetime.now(timezone.utc)

    older = create_prediction(
        db_session,
        prediction_dataset,
        created_at=now - timedelta(days=1),
    )

    newer = create_prediction(
        db_session,
        prediction_dataset,
        created_at=now,
    )

    results = db_session.scalars(
        select(Prediction)
        .where(
            Prediction.dataset_id == prediction_dataset.id
        )
        .order_by(Prediction.created_at.desc())
    ).all()

    assert [p.id for p in results] == [
        newer.id,
        older.id,
    ]
