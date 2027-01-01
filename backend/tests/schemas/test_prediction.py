
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.models import Prediction
from app.schemas import (
    PaginationMeta,
    PredictionBase,
    PredictionComplete,
    PredictionCreate,
    PredictionDetailResponse,
    PredictionEvaluation,
    PredictionFailure,
    PredictionFilter,
    PredictionListResponse,
    PredictionRequest,
    PredictionResponse,
    PredictionStatus,
    PredictionType,
)


MAX_BIGINT = 9223372036854775807

NOW = datetime(2027, 1, 1, tzinfo=timezone.utc)

PREDICTION_TYPES = [
    "forecasting",
    "classification",
    "regression",
    "anomaly_risk",
    "trend_prediction",
]

PREDICTION_STATUSES = [
    "pending",
    "running",
    "completed",
    "failed",
    "evaluated",
]


# ============================================================
# Shared fixtures
# ============================================================


@pytest.fixture
def request_data():
    return {
        "dataset_id": uuid.uuid4(),
        "prediction_type": "forecasting",
        "target_field": "sales",
        "input_data": {
            "historical_sales": [100, 120, 150],
        },
        "prediction_timestamp": NOW + timedelta(days=1),
    }


@pytest.fixture
def creation_data(request_data):
    return {
        **request_data,
        "model_name": "Sales Forecasting Model",
        "model_version": "1.0.0",
        "algorithm": "random_forest",
        "model_parameters": {
            "n_estimators": 100,
        },
        "metadata_info": {
            "training_samples": 1000,
        },
    }


@pytest.fixture
def orm_prediction():
    return Prediction(
        id=uuid.uuid4(),
        dataset_id=uuid.uuid4(),
        prediction_type="forecasting",
        target_field="sales",
        model_name="Sales Forecasting Model",
        model_version="1.0.0",
        algorithm="random_forest",
        status="pending",
        input_data={
            "token": "example-input-secret",
        },
        prediction_result=None,
        actual_result=None,
        confidence_score=None,
        metrics={},
        model_parameters={
            "token": "example-model-secret",
        },
        metadata_info={
            "token": "example-metadata-secret",
        },
        error_message=None,
        duration_ms=None,
        prediction_timestamp=NOW + timedelta(days=1),
        generated_at=None,
        evaluated_at=None,
        created_at=NOW,
        updated_at=NOW,
    )


def configure_status(prediction, status):
    """
    Prepare a valid transient ORM object for a given status.

    No database operations are performed.
    """

    prediction.status = status

    prediction.prediction_result = None
    prediction.actual_result = None
    prediction.generated_at = None
    prediction.evaluated_at = None
    prediction.error_message = None

    if status in {"completed", "evaluated"}:
        prediction.prediction_result = {
            "predicted_sales": 180,
        }

        prediction.generated_at = (
            NOW + timedelta(seconds=10)
        )

        prediction.confidence_score = 0.95
        prediction.duration_ms = 10000

    if status == "evaluated":
        prediction.actual_result = {
            "actual_sales": 175,
        }

        prediction.evaluated_at = (
            NOW + timedelta(days=1)
        )

        prediction.metrics = {
            "absolute_error": 5,
        }

    if status == "failed":
        prediction.error_message = "Example inference failure"

    return prediction


# ============================================================
# Prediction enumerations
# ============================================================


class TestPredictionEnums:

    def test_prediction_types(self):
        assert {
            member.value for member in PredictionType
        } == set(PREDICTION_TYPES)

    def test_prediction_statuses(self):
        assert {
            member.value for member in PredictionStatus
        } == set(PREDICTION_STATUSES)

    @pytest.mark.parametrize(
        "value",
        PREDICTION_TYPES,
    )
    def test_type_conversion(self, value):
        assert PredictionType(value).value == value

    @pytest.mark.parametrize(
        "value",
        PREDICTION_STATUSES,
    )
    def test_status_conversion(self, value):
        assert PredictionStatus(value).value == value


# ============================================================
# Prediction base schema
# ============================================================


class TestPredictionBase:

    def test_valid_base(self):
        prediction = PredictionBase(
            prediction_type="forecasting",
            target_field="sales",
        )

        assert prediction.prediction_type == (
            PredictionType.FORECASTING
        )

        assert prediction.target_field == "sales"
        assert prediction.input_data == {}
        assert prediction.prediction_timestamp is None

    @pytest.mark.parametrize(
        "prediction_type",
        PREDICTION_TYPES,
    )
    def test_supported_prediction_types(
        self, prediction_type
    ):
        prediction = PredictionBase(
            prediction_type=prediction_type,
            target_field="sales",
        )

        assert prediction.prediction_type == (
            PredictionType(prediction_type)
        )

    @pytest.mark.parametrize(
        "prediction_type",
        ["unknown", "", None, "FORECASTING"],
    )
    def test_invalid_prediction_types(
        self, prediction_type
    ):
        with pytest.raises(ValidationError):
            PredictionBase(
                prediction_type=prediction_type,
                target_field="sales",
            )

    @pytest.mark.parametrize(
        "target",
        ["a", "sales", "A" * 150],
    )
    def test_valid_target_fields(self, target):
        prediction = PredictionBase(
            prediction_type="regression",
            target_field=target,
        )

        assert prediction.target_field == target

    @pytest.mark.parametrize(
        "target",
        ["", " ", "   ", None, "A" * 151],
    )
    def test_invalid_target_fields(self, target):
        with pytest.raises(ValidationError):
            PredictionBase(
                prediction_type="regression",
                target_field=target,
            )

    def test_target_whitespace_removed(self):
        prediction = PredictionBase(
            prediction_type="forecasting",
            target_field="  sales  ",
        )

        assert prediction.target_field == "sales"

    @pytest.mark.parametrize(
        "value",
        [
            {},
            {"value": 100},
            {"enabled": True},
            {"missing": None},
            {"values": [1, 2, 3]},
            {"nested": {"temperature": 25.5}},
        ],
    )
    def test_valid_input_data(self, value):
        prediction = PredictionBase(
            prediction_type="forecasting",
            target_field="sales",
            input_data=value,
        )

        assert prediction.input_data == value

    @pytest.mark.parametrize(
        "value",
        [
            None,
            [],
            "invalid",
            123,
            {"value": object()},
        ],
    )
    def test_invalid_input_data(self, value):
        with pytest.raises(ValidationError):
            PredictionBase(
                prediction_type="forecasting",
                target_field="sales",
                input_data=value,
            )

    def test_aware_prediction_timestamp(self):
        prediction = PredictionBase(
            prediction_type="forecasting",
            target_field="sales",
            prediction_timestamp=NOW,
        )

        assert prediction.prediction_timestamp == NOW

    def test_naive_timestamp_rejected(self):
        with pytest.raises(ValidationError):
            PredictionBase(
                prediction_type="forecasting",
                target_field="sales",
                prediction_timestamp=datetime(2027, 1, 1),
            )

    def test_input_hidden_from_repr(self):
        prediction = PredictionBase(
            prediction_type="forecasting",
            target_field="sales",
            input_data={
                "token": "example-sensitive-input",
            },
        )

        assert (
            "example-sensitive-input"
            not in repr(prediction)
        )

    def test_default_input_isolation(self):
        first = PredictionBase(
            prediction_type="forecasting",
            target_field="sales",
        )

        second = PredictionBase(
            prediction_type="forecasting",
            target_field="sales",
        )

        first.input_data["value"] = 100

        assert second.input_data == {}


# ============================================================
# Public prediction request
# ============================================================


class TestPredictionRequest:

    def test_valid_request(self, request_data):
        prediction = PredictionRequest(**request_data)

        assert prediction.dataset_id == (
            request_data["dataset_id"]
        )

        assert prediction.target_field == "sales"

    def test_uuid_string_conversion(self, request_data):
        dataset_id = request_data["dataset_id"]

        request_data["dataset_id"] = str(dataset_id)

        prediction = PredictionRequest(**request_data)

        assert prediction.dataset_id == dataset_id

    @pytest.mark.parametrize(
        "value",
        ["invalid", "", None, 123],
    )
    def test_invalid_dataset_id(
        self, request_data, value
    ):
        request_data["dataset_id"] = value

        with pytest.raises(ValidationError):
            PredictionRequest(**request_data)

    @pytest.mark.parametrize(
        "field",
        [
            "dataset_id",
            "prediction_type",
            "target_field",
        ],
    )
    def test_missing_required_fields(
        self, request_data, field
    ):
        request_data.pop(field)

        with pytest.raises(ValidationError):
            PredictionRequest(**request_data)

    @pytest.mark.parametrize(
        "field, value",
        [
            ("id", uuid.uuid4()),
            ("model_name", "Unauthorized Model"),
            ("model_version", "2.0"),
            ("algorithm", "random_forest"),
            ("model_parameters", {}),
            ("metadata_info", {}),
            ("status", "completed"),
            ("prediction_result", {}),
            ("actual_result", {}),
            ("confidence_score", 1.0),
            ("metrics", {}),
            ("duration_ms", 100),
            ("error_message", "Example error"),
            ("generated_at", NOW),
            ("evaluated_at", NOW),
            ("created_at", NOW),
            ("updated_at", NOW),
        ],
    )
    def test_server_controlled_fields(
        self, request_data, field, value
    ):
        request_data[field] = value

        with pytest.raises(ValidationError):
            PredictionRequest(**request_data)

    def test_request_serialization(self, request_data):
        prediction = PredictionRequest(**request_data)

        assert set(prediction.model_dump()) == {
            "dataset_id",
            "prediction_type",
            "target_field",
            "input_data",
            "prediction_timestamp",
        }


# ============================================================
# Internal prediction creation
# ============================================================


class TestPredictionCreate:

    def test_valid_creation(self, creation_data):
        prediction = PredictionCreate(**creation_data)

        assert prediction.model_name == (
            "Sales Forecasting Model"
        )

        assert prediction.model_version == "1.0.0"
        assert prediction.algorithm == "random_forest"

    @pytest.mark.parametrize(
        "field",
        [
            "dataset_id",
            "prediction_type",
            "target_field",
            "model_name",
            "model_version",
            "algorithm",
        ],
    )
    def test_required_fields(
        self, creation_data, field
    ):
        creation_data.pop(field)

        with pytest.raises(ValidationError):
            PredictionCreate(**creation_data)

    @pytest.mark.parametrize(
        "field, maximum",
        [
            ("model_name", 150),
            ("model_version", 50),
            ("algorithm", 100),
        ],
    )
    def test_valid_text_boundaries(
        self, creation_data, field, maximum
    ):
        creation_data[field] = "A" * maximum

        prediction = PredictionCreate(**creation_data)

        assert len(getattr(prediction, field)) == maximum

    @pytest.mark.parametrize(
        "field, maximum",
        [
            ("model_name", 150),
            ("model_version", 50),
            ("algorithm", 100),
        ],
    )
    def test_text_limit_exceeded(
        self, creation_data, field, maximum
    ):
        creation_data[field] = "A" * (maximum + 1)

        with pytest.raises(ValidationError):
            PredictionCreate(**creation_data)

    @pytest.mark.parametrize(
        "field",
        ["model_name", "model_version", "algorithm"],
    )
    @pytest.mark.parametrize(
        "value",
        ["", "   ", None],
    )
    def test_invalid_model_information(
        self, creation_data, field, value
    ):
        creation_data[field] = value

        with pytest.raises(ValidationError):
            PredictionCreate(**creation_data)

    @pytest.mark.parametrize(
        "field",
        ["model_name", "model_version", "algorithm"],
    )
    def test_model_text_whitespace_removed(
        self, creation_data, field
    ):
        creation_data[field] = "  example  "

        prediction = PredictionCreate(**creation_data)

        assert getattr(prediction, field) == "example"

    @pytest.mark.parametrize(
        "field",
        ["model_parameters", "metadata_info"],
    )
    @pytest.mark.parametrize(
        "value",
        [None, [], "invalid", 123, {"value": object()}],
    )
    def test_invalid_json_configuration(
        self, creation_data, field, value
    ):
        creation_data[field] = value

        with pytest.raises(ValidationError):
            PredictionCreate(**creation_data)

    def test_default_configuration(self, creation_data):
        creation_data.pop("model_parameters")
        creation_data.pop("metadata_info")

        prediction = PredictionCreate(**creation_data)

        assert prediction.model_parameters == {}
        assert prediction.metadata_info == {}

    def test_default_configuration_isolation(
        self, creation_data
    ):
        creation_data.pop("model_parameters")
        creation_data.pop("metadata_info")

        first = PredictionCreate(**creation_data)
        second = PredictionCreate(**creation_data)

        first.model_parameters["value"] = 1
        first.metadata_info["value"] = 2

        assert second.model_parameters == {}
        assert second.metadata_info == {}

    def test_sensitive_fields_hidden_from_repr(
        self, creation_data
    ):
        creation_data["input_data"] = {
            "token": "example-input-secret",
        }

        creation_data["model_parameters"] = {
            "token": "example-model-secret",
        }

        creation_data["metadata_info"] = {
            "token": "example-metadata-secret",
        }

        prediction = PredictionCreate(**creation_data)

        serialized = repr(prediction)

        assert "example-input-secret" not in serialized
        assert "example-model-secret" not in serialized
        assert "example-metadata-secret" not in serialized

    @pytest.mark.parametrize(
        "field, value",
        [
            ("id", uuid.uuid4()),
            ("status", "completed"),
            ("prediction_result", {}),
            ("actual_result", {}),
            ("confidence_score", 0.95),
            ("metrics", {}),
            ("error_message", "Example error"),
            ("duration_ms", 1000),
            ("generated_at", NOW),
            ("evaluated_at", NOW),
            ("created_at", NOW),
            ("updated_at", NOW),
        ],
    )
    def test_protected_fields(
        self, creation_data, field, value
    ):
        creation_data[field] = value

        with pytest.raises(ValidationError):
            PredictionCreate(**creation_data)


# ============================================================
# Prediction completion
# ============================================================


class TestPredictionComplete:

    def test_valid_completion(self):
        completion = PredictionComplete(
            prediction_result={"predicted_sales": 180},
            confidence_score=0.95,
            metrics={"mae": 5.0},
            duration_ms=1000,
        )

        assert completion.prediction_result == {
            "predicted_sales": 180,
        }

        assert completion.confidence_score == 0.95
        assert completion.duration_ms == 1000

    def test_default_fields(self):
        completion = PredictionComplete(
            prediction_result={"value": 100},
        )

        assert completion.confidence_score is None
        assert completion.metrics == {}
        assert completion.duration_ms is None

    def test_missing_prediction_result(self):
        with pytest.raises(ValidationError):
            PredictionComplete()

    @pytest.mark.parametrize(
        "value",
        [
            {},
            {"value": 100},
            {"class": "positive"},
            {"forecast": [100, 120, 150]},
            {"nested": {"value": 100}},
        ],
    )
    def test_valid_prediction_results(self, value):
        completion = PredictionComplete(
            prediction_result=value,
        )

        assert completion.prediction_result == value

    @pytest.mark.parametrize(
        "value",
        [None, [], "invalid", 123, {"value": object()}],
    )
    def test_invalid_prediction_results(self, value):
        with pytest.raises(ValidationError):
            PredictionComplete(
                prediction_result=value,
            )

    @pytest.mark.parametrize(
        "confidence",
        [None, 0.0, 0.25, 0.5, 0.95, 1.0],
    )
    def test_valid_confidence(self, confidence):
        completion = PredictionComplete(
            prediction_result={},
            confidence_score=confidence,
        )

        assert completion.confidence_score == confidence

    @pytest.mark.parametrize(
        "confidence",
        [
            -0.01,
            -1.0,
            1.01,
            2.0,
            float("nan"),
            float("inf"),
            float("-inf"),
            "invalid",
        ],
    )
    def test_invalid_confidence(self, confidence):
        with pytest.raises(ValidationError):
            PredictionComplete(
                prediction_result={},
                confidence_score=confidence,
            )

    @pytest.mark.parametrize(
        "duration",
        [None, 0, 1, 1000, MAX_BIGINT],
    )
    def test_valid_duration(self, duration):
        completion = PredictionComplete(
            prediction_result={},
            duration_ms=duration,
        )

        assert completion.duration_ms == duration

    @pytest.mark.parametrize(
        "duration",
        [-1, -100, MAX_BIGINT + 1, 1.5, "invalid"],
    )
    def test_invalid_duration(self, duration):
        with pytest.raises(ValidationError):
            PredictionComplete(
                prediction_result={},
                duration_ms=duration,
            )

    @pytest.mark.parametrize(
        "metrics",
        [None, [], "invalid", 123, {"value": object()}],
    )
    def test_invalid_metrics(self, metrics):
        with pytest.raises(ValidationError):
            PredictionComplete(
                prediction_result={},
                metrics=metrics,
            )

    @pytest.mark.parametrize(
        "field, value",
        [
            ("id", uuid.uuid4()),
            ("status", "completed"),
            ("generated_at", NOW),
            ("actual_result", {}),
            ("evaluated_at", NOW),
            ("error_message", "Example error"),
        ],
    )
    def test_protected_fields(self, field, value):
        with pytest.raises(ValidationError):
            PredictionComplete(
                prediction_result={},
                **{field: value},
            )

    def test_result_hidden_from_repr(self):
        completion = PredictionComplete(
            prediction_result={
                "token": "example-result-secret",
            },
        )

        assert (
            "example-result-secret"
            not in repr(completion)
        )

    def test_default_metrics_isolation(self):
        first = PredictionComplete(prediction_result={})
        second = PredictionComplete(prediction_result={})

        first.metrics["mae"] = 5

        assert second.metrics == {}


# ============================================================
# Prediction failure
# ============================================================


class TestPredictionFailure:

    def test_valid_failure(self):
        failure = PredictionFailure(
            error_message="Inference failed",
            duration_ms=1000,
        )

        assert failure.error_message == "Inference failed"
        assert failure.duration_ms == 1000

    def test_default_duration(self):
        failure = PredictionFailure(
            error_message="Inference failed",
        )

        assert failure.duration_ms is None

    def test_missing_error_message(self):
        with pytest.raises(ValidationError):
            PredictionFailure()

    @pytest.mark.parametrize(
        "message",
        ["A", "Inference failed", "A" * 5000],
    )
    def test_valid_error_messages(self, message):
        failure = PredictionFailure(
            error_message=message,
        )

        assert failure.error_message == message

    @pytest.mark.parametrize(
        "message",
        ["", " ", "   ", None, "A" * 5001],
    )
    def test_invalid_error_messages(self, message):
        with pytest.raises(ValidationError):
            PredictionFailure(
                error_message=message,
            )

    def test_error_message_trimmed(self):
        failure = PredictionFailure(
            error_message="  Inference failed  ",
        )

        assert failure.error_message == "Inference failed"

    @pytest.mark.parametrize(
        "duration",
        [None, 0, 1000, MAX_BIGINT],
    )
    def test_valid_duration(self, duration):
        failure = PredictionFailure(
            error_message="Inference failed",
            duration_ms=duration,
        )

        assert failure.duration_ms == duration

    @pytest.mark.parametrize(
        "duration",
        [-1, MAX_BIGINT + 1, 1.5, "invalid"],
    )
    def test_invalid_duration(self, duration):
        with pytest.raises(ValidationError):
            PredictionFailure(
                error_message="Inference failed",
                duration_ms=duration,
            )

    def test_error_hidden_from_repr(self):
        failure = PredictionFailure(
            error_message="example-sensitive-error",
        )

        assert (
            "example-sensitive-error"
            not in repr(failure)
        )

    @pytest.mark.parametrize(
        "field, value",
        [
            ("status", "failed"),
            ("prediction_result", {}),
            ("generated_at", NOW),
            ("confidence_score", 0.5),
        ],
    )
    def test_protected_fields(self, field, value):
        with pytest.raises(ValidationError):
            PredictionFailure(
                error_message="Inference failed",
                **{field: value},
            )


# ============================================================
# Prediction evaluation
# ============================================================


class TestPredictionEvaluation:

    def test_valid_evaluation(self):
        evaluation = PredictionEvaluation(
            actual_result={"actual_sales": 175},
            metrics={
                "mae": 5,
                "mse": 25,
            },
        )

        assert evaluation.actual_result == {
            "actual_sales": 175,
        }

        assert evaluation.metrics["mae"] == 5

    def test_default_metrics(self):
        evaluation = PredictionEvaluation(
            actual_result={"value": 100},
        )

        assert evaluation.metrics == {}

    def test_missing_actual_result(self):
        with pytest.raises(ValidationError):
            PredictionEvaluation()

    @pytest.mark.parametrize(
        "value",
        [
            {},
            {"value": 100},
            {"class": "positive"},
            {"values": [1, 2, 3]},
            {"nested": {"value": 100}},
        ],
    )
    def test_valid_actual_results(self, value):
        evaluation = PredictionEvaluation(
            actual_result=value,
        )

        assert evaluation.actual_result == value

    @pytest.mark.parametrize(
        "value",
        [None, [], "invalid", 123, {"value": object()}],
    )
    def test_invalid_actual_results(self, value):
        with pytest.raises(ValidationError):
            PredictionEvaluation(
                actual_result=value,
            )

    @pytest.mark.parametrize(
        "metrics",
        [None, [], "invalid", 123, {"value": object()}],
    )
    def test_invalid_metrics(self, metrics):
        with pytest.raises(ValidationError):
            PredictionEvaluation(
                actual_result={},
                metrics=metrics,
            )

    @pytest.mark.parametrize(
        "field, value",
        [
            ("status", "evaluated"),
            ("prediction_result", {}),
            ("generated_at", NOW),
            ("evaluated_at", NOW),
            ("confidence_score", 0.95),
            ("model_parameters", {}),
        ],
    )
    def test_protected_fields(self, field, value):
        with pytest.raises(ValidationError):
            PredictionEvaluation(
                actual_result={},
                **{field: value},
            )

    def test_actual_result_hidden_from_repr(self):
        evaluation = PredictionEvaluation(
            actual_result={
                "token": "example-actual-secret",
            },
        )

        assert (
            "example-actual-secret"
            not in repr(evaluation)
        )

    def test_default_metrics_isolation(self):
        first = PredictionEvaluation(actual_result={})
        second = PredictionEvaluation(actual_result={})

        first.metrics["mae"] = 5

        assert second.metrics == {}


# ============================================================
# Basic prediction response
# ============================================================


class TestPredictionResponse:

    def test_orm_serialization(self, orm_prediction):
        response = PredictionResponse.model_validate(
            orm_prediction
        )

        assert response.id == orm_prediction.id
        assert response.dataset_id == orm_prediction.dataset_id
        assert response.status == PredictionStatus.PENDING

    def test_response_fields(self, orm_prediction):
        response = PredictionResponse.model_validate(
            orm_prediction
        )

        assert set(response.model_dump()) == {
            "id",
            "dataset_id",
            "prediction_type",
            "target_field",
            "model_name",
            "model_version",
            "algorithm",
            "status",
            "confidence_score",
            "duration_ms",
            "prediction_timestamp",
            "generated_at",
            "evaluated_at",
            "created_at",
            "updated_at",
        }

    def test_internal_fields_excluded(self, orm_prediction):
        response = PredictionResponse.model_validate(
            orm_prediction
        )

        protected_fields = {
            "input_data",
            "prediction_result",
            "actual_result",
            "metrics",
            "model_parameters",
            "metadata_info",
            "error_message",
        }

        assert protected_fields.isdisjoint(
            response.model_dump()
        )

    def test_sensitive_values_excluded(
        self, orm_prediction
    ):
        orm_prediction.prediction_result = {
            "token": "example-result-secret",
        }

        orm_prediction.actual_result = {
            "token": "example-actual-secret",
        }

        orm_prediction.error_message = (
            "example-error-secret"
        )

        response = PredictionResponse.model_validate(
            orm_prediction
        )

        serialized = response.model_dump_json()

        for secret in [
            "example-input-secret",
            "example-model-secret",
            "example-metadata-secret",
            "example-result-secret",
            "example-actual-secret",
            "example-error-secret",
        ]:
            assert secret not in serialized

    @pytest.mark.parametrize(
        "status",
        PREDICTION_STATUSES,
    )
    def test_valid_lifecycle_states(
        self, orm_prediction, status
    ):
        configure_status(orm_prediction, status)

        response = PredictionResponse.model_validate(
            orm_prediction
        )

        assert response.status == PredictionStatus(status)

    @pytest.mark.parametrize(
        "prediction_type",
        PREDICTION_TYPES,
    )
    def test_valid_prediction_types(
        self, orm_prediction, prediction_type
    ):
        orm_prediction.prediction_type = prediction_type

        response = PredictionResponse.model_validate(
            orm_prediction
        )

        assert response.prediction_type == (
            PredictionType(prediction_type)
        )

    @pytest.mark.parametrize(
        "field, value",
        [
            ("prediction_type", "unknown"),
            ("status", "unknown"),
            ("confidence_score", -0.01),
            ("confidence_score", 1.01),
            ("confidence_score", float("nan")),
            ("confidence_score", float("inf")),
            ("duration_ms", -1),
        ],
    )
    def test_invalid_response_fields(
        self, orm_prediction, field, value
    ):
        setattr(orm_prediction, field, value)

        with pytest.raises(ValidationError):
            PredictionResponse.model_validate(
                orm_prediction
            )

    @pytest.mark.parametrize(
        "confidence",
        [None, 0.0, 0.5, 1.0],
    )
    def test_valid_confidence(
        self, orm_prediction, confidence
    ):
        orm_prediction.confidence_score = confidence

        response = PredictionResponse.model_validate(
            orm_prediction
        )

        assert response.confidence_score == confidence

    @pytest.mark.parametrize(
        "duration",
        [None, 0, 1000, MAX_BIGINT],
    )
    def test_valid_duration(
        self, orm_prediction, duration
    ):
        orm_prediction.duration_ms = duration

        response = PredictionResponse.model_validate(
            orm_prediction
        )

        assert response.duration_ms == duration

    @pytest.mark.parametrize(
        "field",
        [
            "prediction_timestamp",
            "generated_at",
            "evaluated_at",
            "created_at",
            "updated_at",
        ],
    )
    def test_naive_timestamps(
        self, orm_prediction, field
    ):
        setattr(
            orm_prediction,
            field,
            datetime(2027, 1, 1),
        )

        with pytest.raises(ValidationError) as exc:
            PredictionResponse.model_validate(
                orm_prediction
            )

        assert any(
            error["loc"] == (field,)
            and error["type"] == "timezone_aware"
            for error in exc.value.errors()
        )


# ============================================================
# Prediction timestamp lifecycle
# ============================================================


class TestPredictionTimestampLifecycle:

    @pytest.mark.parametrize(
        "status",
        ["completed", "evaluated"],
    )
    def test_success_requires_generation_time(
        self, orm_prediction, status
    ):
        configure_status(orm_prediction, status)

        orm_prediction.generated_at = None

        with pytest.raises(
            ValidationError,
            match="Successful prediction requires generated_at",
        ):
            PredictionResponse.model_validate(
                orm_prediction
            )

    def test_evaluated_requires_evaluation_time(
        self, orm_prediction
    ):
        configure_status(orm_prediction, "evaluated")

        orm_prediction.evaluated_at = None

        with pytest.raises(
            ValidationError,
            match="Evaluated prediction requires evaluated_at",
        ):
            PredictionResponse.model_validate(
                orm_prediction
            )

    def test_generation_before_creation_rejected(
        self, orm_prediction
    ):
        configure_status(orm_prediction, "completed")

        orm_prediction.generated_at = (
            NOW - timedelta(seconds=1)
        )

        with pytest.raises(
            ValidationError,
            match="generated_at cannot precede created_at",
        ):
            PredictionResponse.model_validate(
                orm_prediction
            )

    def test_evaluation_before_generation_rejected(
        self, orm_prediction
    ):
        configure_status(orm_prediction, "evaluated")

        orm_prediction.evaluated_at = (
            orm_prediction.generated_at
            - timedelta(seconds=1)
        )

        with pytest.raises(
            ValidationError,
            match="evaluated_at cannot precede generated_at",
        ):
            PredictionResponse.model_validate(
                orm_prediction
            )

    def test_equal_timestamps_allowed(
        self, orm_prediction
    ):
        configure_status(orm_prediction, "evaluated")

        orm_prediction.generated_at = NOW
        orm_prediction.evaluated_at = NOW

        response = PredictionResponse.model_validate(
            orm_prediction
        )

        assert response.created_at == response.generated_at
        assert response.generated_at == response.evaluated_at

    def test_valid_timestamp_order(
        self, orm_prediction
    ):
        configure_status(orm_prediction, "evaluated")

        response = PredictionResponse.model_validate(
            orm_prediction
        )

        assert (
            response.created_at
            <= response.generated_at
            <= response.evaluated_at
        )

    
    @pytest.mark.parametrize(
        "status",
        ["pending", "running", "failed"],
    )
    def test_evaluation_without_generation_rejected(
        self, orm_prediction, status
    ):
        orm_prediction.status = status
        orm_prediction.generated_at = None
        orm_prediction.evaluated_at = NOW

        with pytest.raises(
            ValidationError,
            match="evaluated_at requires generated_at",
        ):
            PredictionResponse.model_validate(
                orm_prediction
            )


# ============================================================
# Internal detailed response
# ============================================================


class TestPredictionDetailResponse:

    def test_orm_serialization(self, orm_prediction):
        response = PredictionDetailResponse.model_validate(
            orm_prediction
        )

        assert response.id == orm_prediction.id

        assert response.input_data == (
            orm_prediction.input_data
        )

    def test_detail_response_fields(
        self, orm_prediction
    ):
        summary = PredictionResponse.model_validate(
            orm_prediction
        )

        detail = PredictionDetailResponse.model_validate(
            orm_prediction
        )

        additional_fields = {
            "input_data",
            "prediction_result",
            "actual_result",
            "metrics",
            "model_parameters",
            "metadata_info",
            "error_message",
        }

        assert set(detail.model_dump()) == (
            set(summary.model_dump()) | additional_fields
        )

        assert len(detail.model_dump()) == 22

    @pytest.mark.parametrize(
        "status",
        PREDICTION_STATUSES,
    )
    def test_valid_lifecycle_states(
        self, orm_prediction, status
    ):
        configure_status(orm_prediction, status)

        detail = PredictionDetailResponse.model_validate(
            orm_prediction
        )

        assert detail.status == PredictionStatus(status)

    @pytest.mark.parametrize(
        "status",
        ["completed", "evaluated"],
    )
    def test_success_requires_prediction_result(
        self, orm_prediction, status
    ):
        configure_status(orm_prediction, status)

        orm_prediction.prediction_result = None

        with pytest.raises(
            ValidationError,
            match="Successful prediction requires prediction_result",
        ):
            PredictionDetailResponse.model_validate(
                orm_prediction
            )

    def test_evaluated_requires_actual_result(
        self, orm_prediction
    ):
        configure_status(orm_prediction, "evaluated")

        orm_prediction.actual_result = None

        with pytest.raises(
            ValidationError,
            match="Evaluated prediction requires actual_result",
        ):
            PredictionDetailResponse.model_validate(
                orm_prediction
            )

    @pytest.mark.parametrize(
        "message",
        [None, "", " ", "   ", "\t\n"],
    )
    def test_failed_requires_error_message(
        self, orm_prediction, message
    ):
        configure_status(orm_prediction, "failed")

        orm_prediction.error_message = message

        with pytest.raises(
            ValidationError,
            match="Failed prediction requires a non-empty error message",
        ):
            PredictionDetailResponse.model_validate(
                orm_prediction
            )

    def test_empty_result_object_allowed(
        self, orm_prediction
    ):
        configure_status(orm_prediction, "completed")

        orm_prediction.prediction_result = {}

        detail = PredictionDetailResponse.model_validate(
            orm_prediction
        )

        assert detail.prediction_result == {}

    def test_empty_actual_object_allowed(
        self, orm_prediction
    ):
        configure_status(orm_prediction, "evaluated")

        orm_prediction.actual_result = {}

        detail = PredictionDetailResponse.model_validate(
            orm_prediction
        )

        assert detail.actual_result == {}

    @pytest.mark.parametrize(
        "field",
        [
            "input_data",
            "metrics",
            "model_parameters",
            "metadata_info",
        ],
    )
    @pytest.mark.parametrize(
        "value",
        [None, [], "invalid", 123, {"value": object()}],
    )
    def test_invalid_required_json_fields(
        self, orm_prediction, field, value
    ):
        setattr(orm_prediction, field, value)

        with pytest.raises(ValidationError):
            PredictionDetailResponse.model_validate(
                orm_prediction
            )

    @pytest.mark.parametrize(
        "field",
        ["prediction_result", "actual_result"],
    )
    @pytest.mark.parametrize(
        "value",
        [[], "invalid", 123, {"value": object()}],
    )
    def test_invalid_optional_json_fields(
        self, orm_prediction, field, value
    ):
        setattr(orm_prediction, field, value)

        with pytest.raises(ValidationError):
            PredictionDetailResponse.model_validate(
                orm_prediction
            )

    def test_sensitive_fields_hidden_from_repr(
        self, orm_prediction
    ):
        orm_prediction.prediction_result = {
            "token": "example-result-secret",
        }

        orm_prediction.actual_result = {
            "token": "example-actual-secret",
        }

        orm_prediction.error_message = (
            "example-error-secret"
        )

        detail = PredictionDetailResponse.model_validate(
            orm_prediction
        )

        serialized = repr(detail)

        for secret in [
            "example-input-secret",
            "example-model-secret",
            "example-metadata-secret",
            "example-result-secret",
            "example-actual-secret",
            "example-error-secret",
        ]:
            assert secret not in serialized

    def test_internal_serialization_preserves_data(
        self, orm_prediction
    ):
        configure_status(orm_prediction, "evaluated")

        detail = PredictionDetailResponse.model_validate(
            orm_prediction
        )

        data = detail.model_dump()

        assert data["prediction_result"] == {
            "predicted_sales": 180,
        }

        assert data["actual_result"] == {
            "actual_sales": 175,
        }

        assert data["metrics"]["absolute_error"] == 5

        # repr=False is not a serialization exclusion.
        assert data["input_data"] == (
            orm_prediction.input_data
        )

    def test_inherited_timestamp_validation(
        self, orm_prediction
    ):
        configure_status(orm_prediction, "completed")

        orm_prediction.generated_at = None

        with pytest.raises(
            ValidationError,
            match="Successful prediction requires generated_at",
        ):
            PredictionDetailResponse.model_validate(
                orm_prediction
            )


# ============================================================
# Prediction filtering
# ============================================================


class TestPredictionFilter:

    def test_default_filters(self):
        filters = PredictionFilter()

        assert filters.limit == 20
        assert filters.offset == 0
        assert filters.sort_by == "created_at"
        assert filters.dataset_id is None
        assert filters.status is None
        assert filters.prediction_type is None

    def test_combined_filters(self):
        dataset_id = uuid.uuid4()

        filters = PredictionFilter(
            dataset_id=dataset_id,
            prediction_type="forecasting",
            status="completed",
            target_field="sales",
            model_name="Sales Model",
            model_version="1.0",
            algorithm="random_forest",
            min_confidence=0.5,
            max_confidence=1.0,
            min_duration_ms=0,
            max_duration_ms=10000,
            limit=50,
        )

        assert filters.dataset_id == dataset_id

        assert filters.prediction_type == (
            PredictionType.FORECASTING
        )

        assert filters.status == PredictionStatus.COMPLETED
        assert filters.min_confidence == 0.5
        assert filters.max_confidence == 1.0
        assert filters.limit == 50

    @pytest.mark.parametrize(
        "prediction_type",
        PREDICTION_TYPES,
    )
    def test_prediction_type_filters(
        self, prediction_type
    ):
        filters = PredictionFilter(
            prediction_type=prediction_type,
        )

        assert filters.prediction_type == (
            PredictionType(prediction_type)
        )

    @pytest.mark.parametrize(
        "status",
        PREDICTION_STATUSES,
    )
    def test_status_filters(self, status):
        filters = PredictionFilter(status=status)

        assert filters.status == PredictionStatus(status)

    @pytest.mark.parametrize(
        "minimum, maximum",
        [
            (0.0, 1.0),
            (0.5, 0.9),
            (0.5, 0.5),
            (None, 1.0),
            (0.0, None),
            (None, None),
        ],
    )
    def test_valid_confidence_ranges(
        self, minimum, maximum
    ):
        filters = PredictionFilter(
            min_confidence=minimum,
            max_confidence=maximum,
        )

        assert filters.min_confidence == minimum
        assert filters.max_confidence == maximum

    @pytest.mark.parametrize(
        "minimum, maximum",
        [
            (0, 0),
            (0, 1000),
            (100, 10000),
            (None, 1000),
            (100, None),
            (None, None),
        ],
    )
    def test_valid_duration_ranges(
        self, minimum, maximum
    ):
        filters = PredictionFilter(
            min_duration_ms=minimum,
            max_duration_ms=maximum,
        )

        assert filters.min_duration_ms == minimum
        assert filters.max_duration_ms == maximum

    @pytest.mark.parametrize(
        "field_from, field_to",
        [
            ("generated_from", "generated_to"),
            ("created_from", "created_to"),
        ],
    )
    def test_valid_date_ranges(
        self, field_from, field_to
    ):
        end = NOW + timedelta(days=1)

        filters = PredictionFilter(
            **{
                field_from: NOW,
                field_to: end,
            }
        )

        assert getattr(filters, field_from) == NOW
        assert getattr(filters, field_to) == end

    @pytest.mark.parametrize(
        "field_from, field_to",
        [
            ("generated_from", "generated_to"),
            ("created_from", "created_to"),
        ],
    )
    def test_equal_date_ranges(
        self, field_from, field_to
    ):
        filters = PredictionFilter(
            **{
                field_from: NOW,
                field_to: NOW,
            }
        )

        assert getattr(filters, field_from) == (
            getattr(filters, field_to)
        )

    @pytest.mark.parametrize(
        "field_from, field_to, range_name",
        [
            (
                "generated_from",
                "generated_to",
                "generation date",
            ),
            (
                "created_from",
                "created_to",
                "creation date",
            ),
        ],
    )
    def test_reversed_date_ranges(
        self, field_from, field_to, range_name
    ):
        with pytest.raises(
            ValidationError,
            match=f"Invalid {range_name} range",
        ):
            PredictionFilter(
                **{
                    field_from: NOW,
                    field_to: NOW - timedelta(days=1),
                }
            )

    def test_reversed_confidence_range(self):
        with pytest.raises(
            ValidationError,
            match="Invalid confidence range",
        ):
            PredictionFilter(
                min_confidence=0.9,
                max_confidence=0.2,
            )

    def test_reversed_duration_range(self):
        with pytest.raises(
            ValidationError,
            match="Invalid duration range",
        ):
            PredictionFilter(
                min_duration_ms=1000,
                max_duration_ms=100,
            )

    @pytest.mark.parametrize(
        "field",
        [
            "prediction_type",
            "target_field",
            "model_name",
            "status",
            "confidence_score",
            "duration_ms",
            "prediction_timestamp",
            "generated_at",
            "evaluated_at",
            "created_at",
            "updated_at",
        ],
    )
    def test_allowed_sort_fields(self, field):
        filters = PredictionFilter(sort_by=field)

        assert filters.sort_by == field

    @pytest.mark.parametrize(
        "order",
        ["asc", "desc"],
    )
    def test_valid_sort_orders(self, order):
        filters = PredictionFilter(sort_order=order)

        assert filters.sort_order.value == order

    @pytest.mark.parametrize(
        "field",
        [
            "target_field",
            "model_name",
            "model_version",
            "algorithm",
        ],
    )
    def test_filter_text_trimmed(self, field):
        filters = PredictionFilter(
            **{field: "  example  "}
        )

        assert getattr(filters, field) == "example"

    @pytest.mark.parametrize(
        "data",
        [
            {"dataset_id": "invalid"},
            {"prediction_type": "unknown"},
            {"status": "unknown"},
            {"target_field": ""},
            {"target_field": "A" * 151},
            {"model_name": "   "},
            {"model_name": "A" * 151},
            {"model_version": "A" * 51},
            {"algorithm": "A" * 101},
            {"min_confidence": -0.01},
            {"max_confidence": 1.01},
            {"min_confidence": float("nan")},
            {"max_confidence": float("inf")},
            {"min_duration_ms": -1},
            {"max_duration_ms": -1},
            {"sort_by": "input_data"},
            {"sort_by": "prediction_result"},
            {"sort_by": "actual_result"},
            {"sort_by": "model_parameters"},
            {"sort_by": "metadata_info"},
            {"sort_by": "error_message"},
            {"sort_order": "invalid"},
            {"limit": 0},
            {"limit": 101},
            {"offset": -1},
            {"generated_from": "2027-01-01T00:00:00"},
            {"generated_to": "2027-01-01T00:00:00"},
            {"created_from": "2027-01-01T00:00:00"},
            {"created_to": "2027-01-01T00:00:00"},
            {"unknown_field": True},
        ],
    )
    def test_invalid_filters(self, data):
        with pytest.raises(ValidationError):
            PredictionFilter(**data)


# ============================================================
# Prediction pagination
# ============================================================


class TestPredictionListResponse:

    def test_empty_response(self):
        response = PredictionListResponse(
            items=[],
            pagination=PaginationMeta(
                total=0,
                limit=20,
                offset=0,
            ),
        )

        assert response.items == []
        assert response.pagination.total_pages == 0
        assert response.pagination.has_next is False

    def test_populated_response(self, orm_prediction):
        prediction = PredictionResponse.model_validate(
            orm_prediction
        )

        response = PredictionListResponse(
            items=[prediction],
            pagination=PaginationMeta(
                total=1,
                limit=20,
                offset=0,
            ),
        )

        assert len(response.items) == 1

        assert response.items[0].id == (
            orm_prediction.id
        )

    def test_multiple_predictions(self, orm_prediction):
        first = PredictionResponse.model_validate(
            orm_prediction
        )

        orm_prediction.id = uuid.uuid4()

        second = PredictionResponse.model_validate(
            orm_prediction
        )

        response = PredictionListResponse(
            items=[first, second],
            pagination=PaginationMeta(
                total=2,
                limit=20,
                offset=0,
            ),
        )

        assert len(response.items) == 2
        assert response.items[0].id != response.items[1].id

    def test_pagination_metadata(self):
        response = PredictionListResponse(
            items=[],
            pagination=PaginationMeta(
                total=100,
                limit=20,
                offset=20,
            ),
        )

        assert response.pagination.total_pages == 5
        assert response.pagination.has_next is True
        assert response.pagination.has_previous is True

    def test_sensitive_values_excluded(
        self, orm_prediction
    ):
        prediction = PredictionResponse.model_validate(
            orm_prediction
        )

        response = PredictionListResponse(
            items=[prediction],
            pagination=PaginationMeta(
                total=1,
                limit=20,
                offset=0,
            ),
        )

        serialized = response.model_dump_json()

        assert "example-input-secret" not in serialized
        assert "example-model-secret" not in serialized
        assert "example-metadata-secret" not in serialized

    def test_invalid_nested_prediction(self):
        with pytest.raises(ValidationError):
            PredictionListResponse(
                items=[{"id": "invalid"}],
                pagination=PaginationMeta(
                    total=1,
                    limit=20,
                    offset=0,
                ),
            )

    def test_invalid_pagination(self):
        with pytest.raises(ValidationError):
            PredictionListResponse(
                items=[],
                pagination={
                    "total": -1,
                    "limit": 20,
                    "offset": 0,
                },
            )
