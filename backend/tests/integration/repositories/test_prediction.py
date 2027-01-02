"""Integration tests for PredictionRepository."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.models.prediction import Prediction

from app.repositories import (
    BaseRepository,
    DataSourceRepository,
    DatasetRepository,
    PageResult,
    PredictionRepository,
    PredictionStateConflict,
    UserRepository,
)

from app.schemas.limits import MAX_BIGINT

from app.schemas.prediction import (
    PredictionResponse,
    PredictionDetailResponse,
)


@pytest.fixture
def repository(db_session):
    return PredictionRepository(db_session)


@pytest.fixture
def owners(db_session):

    users = UserRepository(db_session)

    return [
        users.create({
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
            "name": "Prediction Source",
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


def create_prediction(
    repository,
    owner,
    dataset,
    **overrides,
):

    values = {
        "prediction_type": "forecasting",
        "target_field": "revenue",
        "model_name": "Revenue Model",
        "model_version": "1.0",
        "algorithm": "linear_regression",
        "input_data": {"previous_revenue": 100},
        "model_parameters": {"fit_intercept": True},
        "metadata_info": {"environment": "test"},
    }

    values.update(overrides)

    return repository.create_owned(
        owner.id,
        dataset.id,
        values,
    )


@pytest.fixture
def prediction(repository, owners, datasets):

    return create_prediction(
        repository,
        owners[0],
        datasets[0],
    )


@pytest.fixture
def running(repository, owners, prediction):

    return repository.start(
        prediction.id,
        owners[0].id,
    )


@pytest.fixture
def completed(repository, owners, running):

    return repository.complete(
        running.id,
        owners[0].id,
        {"value": 120},
        confidence_score=0.9,
        metrics={"inference_score": 0.8},
        duration_ms=100,
    )


class TestArchitecture:

    def test_inheritance(self):
        assert issubclass(
            PredictionRepository,
            BaseRepository,
        )

    def test_model(self, repository):
        assert repository.model is Prediction

    def test_update_policy(self, repository):
        assert not repository.updatable_fields

    def test_statuses(self, repository):

        assert repository.statuses == {
            "pending",
            "running",
            "completed",
            "failed",
            "evaluated",
        }

    def test_conflict_type(self):

        assert issubclass(
            PredictionStateConflict,
            ValueError,
        )


class TestCreation:

    def test_defaults(self, prediction):

        assert prediction.status == "pending"
        assert prediction.prediction_result is None
        assert prediction.actual_result is None
        assert prediction.confidence_score is None
        assert prediction.generated_at is None
        assert prediction.evaluated_at is None
        assert prediction.duration_ms is None
        assert prediction.metrics == {}
        assert prediction.error_message is None

    @pytest.mark.parametrize(
        "kind",
        sorted(PredictionRepository.prediction_types),
    )
    def test_prediction_types(
        self, repository, owners, datasets, kind
    ):

        result = create_prediction(
            repository,
            owners[0],
            datasets[0],
            prediction_type=kind,
        )

        assert result.prediction_type == kind

    @pytest.mark.parametrize(
        "kind",
        ["", "unknown", None, True, 123, []],
    )
    def test_invalid_types(
        self, repository, owners, datasets, kind
    ):

        with pytest.raises(ValueError):

            create_prediction(
                repository,
                owners[0],
                datasets[0],
                prediction_type=kind,
            )

    @pytest.mark.parametrize(
        "field,maximum",
        [
            ("target_field", 150),
            ("model_name", 150),
            ("model_version", 50),
            ("algorithm", 100),
        ],
    )
    @pytest.mark.parametrize(
        "value",
        ["", " ", None, True, 123, "bad\x00text", "\ud800"],
    )
    def test_invalid_text(
        self, repository, owners, datasets,
        field, maximum, value
    ):

        with pytest.raises(ValueError):

            create_prediction(
                repository,
                owners[0],
                datasets[0],
                **{field: value},
            )

    @pytest.mark.parametrize(
        "field,maximum",
        [
            ("target_field", 150),
            ("model_name", 150),
            ("model_version", 50),
            ("algorithm", 100),
        ],
    )
    def test_text_boundaries(
        self, repository, owners, datasets,
        field, maximum
    ):

        result = create_prediction(
            repository,
            owners[0],
            datasets[0],
            **{field: "x" * maximum},
        )

        assert len(getattr(result, field)) == maximum

        with pytest.raises(ValueError):

            create_prediction(
                repository,
                owners[0],
                datasets[0],
                **{field: "x" * (maximum + 1)},
            )

    @pytest.mark.parametrize(
        "field",
        [
            "input_data",
            "model_parameters",
            "metadata_info",
        ],
    )
    @pytest.mark.parametrize(
        "value",
        [
            None,
            [],
            True,
            123,
            "invalid",
            {"value": float("nan")},
            {"value": float("inf")},
            {"value": "bad\x00text"},
            {"value": "\ud800"},
            {"value": object()},
        ],
    )
    def test_invalid_json(
        self, repository, owners, datasets,
        field, value
    ):

        with pytest.raises(ValueError):

            create_prediction(
                repository,
                owners[0],
                datasets[0],
                **{field: value},
            )

    @pytest.mark.parametrize(
        "field",
        [
            "status",
            "id",
            "dataset_id",
            "confidence_score",
            "prediction_result",
            "actual_result",
            "generated_at",
            "evaluated_at",
            "duration_ms",
            "error_message",
            "metrics",
        ],
    )
    def test_protected_fields(
        self, repository, owners, datasets, field
    ):

        with pytest.raises(ValueError):

            create_prediction(
                repository,
                owners[0],
                datasets[0],
                **{field: None},
            )

    def test_timestamp(
        self, repository, owners, datasets
    ):

        timestamp = datetime.now(timezone.utc)

        result = create_prediction(
            repository,
            owners[0],
            datasets[0],
            prediction_timestamp=timestamp,
        )

        assert result.prediction_timestamp == timestamp

    def test_naive_timestamp(
        self, repository, owners, datasets
    ):

        with pytest.raises(ValueError):

            create_prediction(
                repository,
                owners[0],
                datasets[0],
                prediction_timestamp=datetime(2027, 1, 1),
            )


class TestOwnership:

    def test_owned_lookup(
        self, repository, owners, prediction
    ):

        assert repository.get_owned_by_id(
            prediction.id, owners[0].id
        ).id == prediction.id

        assert repository.prediction_exists(
            prediction.id, owners[0].id
        )

    def test_cross_owner_lookup(
        self, repository, owners, prediction
    ):

        assert repository.get_owned_by_id(
            prediction.id, owners[1].id
        ) is None

        assert not repository.prediction_exists(
            prediction.id, owners[1].id
        )

    def test_cross_owner_creation(
        self, repository, owners, datasets
    ):

        with pytest.raises(LookupError):

            create_prediction(
                repository,
                owners[1],
                datasets[0],
            )

    @pytest.mark.parametrize(
        "method,args",
        [
            ("start", ()),
            ("complete", ({"value": 10},)),
            ("fail", ("Test failure",)),
            ("evaluate", ({"value": 12},)),
        ],
    )
    def test_cross_owner_mutation(
        self, repository, owners, prediction,
        method, args
    ):

        with pytest.raises(LookupError):

            getattr(repository, method)(
                prediction.id,
                owners[1].id,
                *args,
            )

    @pytest.mark.parametrize(
        "owner",
        [None, "", True, 123, []],
    )
    def test_invalid_owner(
        self, repository, prediction, owner
    ):

        with pytest.raises(ValueError):

            repository.get_owned_by_id(
                prediction.id,
                owner,
            )

    def test_missing_prediction(
        self, repository, owners
    ):

        with pytest.raises(LookupError):

            repository.start(
                uuid4(),
                owners[0].id,
            )


class TestLifecycle:

    def test_start(self, running):
        assert running.status == "running"

    def test_complete(self, completed):

        assert completed.status == "completed"
        assert completed.prediction_result == {"value": 120}
        assert completed.confidence_score == 0.9
        assert completed.duration_ms == 100
        assert completed.generated_at >= completed.created_at
        assert completed.error_message is None

    def test_fail(self, repository, owners, running):

        result = repository.fail(
            running.id,
            owners[0].id,
            "Inference failed",
            duration_ms=50,
        )

        assert result.status == "failed"
        assert result.error_message == "Inference failed"
        assert result.duration_ms == 50
        assert result.prediction_result is None
        assert result.generated_at is None

    def test_evaluate(
        self, repository, owners, completed
    ):

        result = repository.evaluate(
            completed.id,
            owners[0].id,
            {"value": 125},
            metrics={"absolute_error": 5},
        )

        assert result.status == "evaluated"
        assert result.actual_result == {"value": 125}
        assert result.prediction_result == {"value": 120}
        assert result.evaluated_at >= result.generated_at

        assert result.metrics == {
            "inference_score": 0.8,
            "absolute_error": 5,
        }

    def test_metric_collision(
        self, repository, owners, completed
    ):

        result = repository.evaluate(
            completed.id,
            owners[0].id,
            {"value": 125},
            metrics={"inference_score": 0.7},
        )

        assert result.metrics["inference_score"] == 0.7

    @pytest.mark.parametrize(
        "method,args",
        [
            ("complete", ({"value": 1},)),
            ("fail", ("Failure",)),
            ("evaluate", ({"value": 2},)),
        ],
    )
    def test_pending_transitions(
        self, repository, owners, prediction,
        method, args
    ):

        with pytest.raises(PredictionStateConflict):

            getattr(repository, method)(
                prediction.id,
                owners[0].id,
                *args,
            )

        assert prediction.status == "pending"

    @pytest.mark.parametrize(
        "method,args",
        [
            ("start", ()),
            ("evaluate", ({"value": 2},)),
        ],
    )
    def test_running_transitions(
        self, repository, owners, running,
        method, args
    ):

        with pytest.raises(PredictionStateConflict):

            getattr(repository, method)(
                running.id,
                owners[0].id,
                *args,
            )

    @pytest.mark.parametrize(
        "method,args",
        [
            ("start", ()),
            ("complete", ({"value": 1},)),
            ("fail", ("Failure",)),
        ],
    )
    def test_completed_transitions(
        self, repository, owners, completed,
        method, args
    ):

        with pytest.raises(PredictionStateConflict):

            getattr(repository, method)(
                completed.id,
                owners[0].id,
                *args,
            )

    @pytest.mark.parametrize(
        "terminal",
        ["failed", "evaluated"],
    )
    @pytest.mark.parametrize(
        "method,args",
        [
            ("start", ()),
            ("complete", ({"value": 1},)),
            ("fail", ("Failure",)),
            ("evaluate", ({"value": 2},)),
        ],
    )
    def test_terminal_protection(
        self, repository, owners, running,
        terminal, method, args
    ):

        owner_id = owners[0].id

        if terminal == "failed":

            repository.fail(
                running.id,
                owner_id,
                "Failure",
            )

        else:

            repository.complete(
                running.id,
                owner_id,
                {"value": 1},
            )

            repository.evaluate(
                running.id,
                owner_id,
                {"value": 2},
            )

        with pytest.raises(PredictionStateConflict):

            getattr(repository, method)(
                running.id,
                owner_id,
                *args,
            )

        assert running.status == terminal


class TestResultValidation:

    @pytest.mark.parametrize(
        "confidence",
        [
            -0.01,
            1.01,
            True,
            False,
            "0.9",
            [],
            float("nan"),
            float("inf"),
            float("-inf"),
        ],
    )
    def test_invalid_confidence(
        self, repository, owners, running, confidence
    ):

        with pytest.raises(ValueError):

            repository.complete(
                running.id,
                owners[0].id,
                {},
                confidence_score=confidence,
            )

        assert running.status == "running"

    @pytest.mark.parametrize(
        "confidence",
        [0, 0.5, 1, None],
    )
    def test_valid_confidence(
        self, repository, owners, running, confidence
    ):

        result = repository.complete(
            running.id,
            owners[0].id,
            {},
            confidence_score=confidence,
        )

        assert result.confidence_score == confidence

    @pytest.mark.parametrize(
        "duration",
        [-1, True, 1.5, "100", MAX_BIGINT + 1],
    )
    @pytest.mark.parametrize(
        "method,args",
        [
            ("complete", ({},)),
            ("fail", ("Failure",)),
        ],
    )
    def test_invalid_duration(
        self, repository, owners, running,
        duration, method, args
    ):

        with pytest.raises(ValueError):

            getattr(repository, method)(
                running.id,
                owners[0].id,
                *args,
                duration_ms=duration,
            )

    @pytest.mark.parametrize(
        "duration",
        [0, 100, MAX_BIGINT, None],
    )
    def test_valid_duration(
        self, repository, owners, running, duration
    ):

        result = repository.complete(
            running.id,
            owners[0].id,
            {},
            duration_ms=duration,
        )

        assert result.duration_ms == duration

    @pytest.mark.parametrize(
        "value",
        [
            None,
            [],
            True,
            "invalid",
            {"value": float("nan")},
            {"value": "bad\x00text"},
            {"value": "\ud800"},
        ],
    )
    def test_invalid_result(
        self, repository, owners, running, value
    ):

        with pytest.raises(ValueError):

            repository.complete(
                running.id,
                owners[0].id,
                value,
            )

    @pytest.mark.parametrize(
        "value",
        [
            None,
            [],
            True,
            "invalid",
            {"value": float("inf")},
        ],
    )
    def test_invalid_actual_result(
        self, repository, owners, completed, value
    ):

        with pytest.raises(ValueError):

            repository.evaluate(
                completed.id,
                owners[0].id,
                value,
            )

    @pytest.mark.parametrize(
        "message",
        [
            "",
            " ",
            None,
            True,
            "x" * 5001,
            "bad\x00text",
            "\ud800",
        ],
    )
    def test_invalid_error_message(
        self, repository, owners, running, message
    ):

        with pytest.raises(ValueError):

            repository.fail(
                running.id,
                owners[0].id,
                message,
            )

    @pytest.mark.parametrize(
        "metrics",
        [[], True, "invalid", {"score": float("nan")}],
    )
    def test_invalid_completion_metrics(
        self, repository, owners, running, metrics
    ):

        with pytest.raises(ValueError):

            repository.complete(
                running.id,
                owners[0].id,
                {},
                metrics=metrics,
            )

    @pytest.mark.parametrize(
        "metrics",
        [[], True, "invalid", {"score": float("nan")}],
    )
    def test_invalid_evaluation_metrics(
        self, repository, owners, completed, metrics
    ):

        with pytest.raises(ValueError):

            repository.evaluate(
                completed.id,
                owners[0].id,
                {},
                metrics=metrics,
            )


class TestFiltering:

    @pytest.mark.parametrize(
        "filters,expected",
        [
            ({"prediction_type": "forecasting"}, 1),
            ({"prediction_type": "classification"}, 0),
            ({"status": "completed"}, 1),
            ({"status": "pending"}, 0),
            ({"target_field": "revenue"}, 1),
            ({"target_field": "unknown"}, 0),
            ({"model_name": "Revenue Model"}, 1),
            ({"model_name": "Unknown Model"}, 0),
            ({"model_version": "1.0"}, 1),
            ({"model_version": "2.0"}, 0),
            ({"algorithm": "linear_regression"}, 1),
            ({"algorithm": "random_forest"}, 0),
            ({"min_confidence": 0.9}, 1),
            ({"min_confidence": 0.95}, 0),
            ({"max_confidence": 0.9}, 1),
            ({"max_confidence": 0.8}, 0),
            ({"min_duration_ms": 100}, 1),
            ({"min_duration_ms": 101}, 0),
            ({"max_duration_ms": 100}, 1),
            ({"max_duration_ms": 99}, 0),
        ],
    )
    def test_filters(
        self, repository, owners, completed,
        filters, expected
    ):

        result = repository.list_predictions(
            owners[0].id,
            **filters,
        )

        assert isinstance(result, PageResult)
        assert result.total == expected

        assert repository.count_predictions(
            owners[0].id,
            **filters,
        ) == expected

    def test_dataset_filter(
        self, repository, owners, datasets, prediction
    ):

        assert repository.count_predictions(
            owners[0].id,
            dataset_id=datasets[0].id,
        ) == 1

        assert repository.count_predictions(
            owners[0].id,
            dataset_id=datasets[1].id,
        ) == 0

    def test_date_filters(
        self, repository, owners, completed
    ):

        assert repository.count_predictions(
            owners[0].id,
            created_from=completed.created_at,
            created_to=completed.created_at,
            generated_from=completed.generated_at,
            generated_to=completed.generated_at,
        ) == 1

        assert repository.count_predictions(
            owners[0].id,
            generated_from=completed.generated_at
            + timedelta(seconds=1),
        ) == 0

    @pytest.mark.parametrize(
        "filters",
        [
            {"status": "unknown"},
            {"prediction_type": "unknown"},
            {"dataset_id": "invalid"},
            {"min_confidence": True},
            {"min_confidence": -1},
            {"max_confidence": 2},
            {"min_confidence": 0.9, "max_confidence": 0.1},
            {"min_duration_ms": -1},
            {"max_duration_ms": MAX_BIGINT + 1},
            {"min_duration_ms": 10, "max_duration_ms": 1},
            {"target_field": ""},
            {"model_name": "bad\x00text"},
            {"model_version": "\ud800"},
            {"created_from": datetime(2027, 1, 1)},
            {"generated_to": "invalid"},
            {
                "created_from": datetime(
                    2027, 2, 1, tzinfo=timezone.utc
                ),
                "created_to": datetime(
                    2027, 1, 1, tzinfo=timezone.utc
                ),
            },
        ],
    )
    def test_invalid_filters(
        self, repository, owners, filters
    ):

        with pytest.raises(ValueError):

            repository.list_predictions(
                owners[0].id,
                **filters,
            )

    @pytest.mark.parametrize(
        "sort_by",
        sorted(PredictionRepository.sortable_fields),
    )
    @pytest.mark.parametrize(
        "sort_order",
        ["asc", "desc"],
    )
    def test_allowed_sort(
        self, repository, owners, completed,
        sort_by, sort_order
    ):

        result = repository.list_predictions(
            owners[0].id,
            sort_by=sort_by,
            sort_order=sort_order,
        )

        assert result.total == 1

    @pytest.mark.parametrize(
        "sort_by",
        [
            "",
            "input_data",
            "prediction_result",
            "actual_result",
            "model_parameters",
            "error_message",
            "__dict__",
        ],
    )
    def test_invalid_sort(
        self, repository, owners, sort_by
    ):

        with pytest.raises(ValueError):

            repository.list_predictions(
                owners[0].id,
                sort_by=sort_by,
            )

    def test_pagination(
        self, repository, owners, datasets
    ):

        for index in range(5):

            create_prediction(
                repository,
                owners[0],
                datasets[0],
                target_field=f"field_{index}",
            )

        first = repository.list_predictions(
            owners[0].id,
            limit=2,
            offset=0,
            sort_by="target_field",
            sort_order="asc",
        )

        second = repository.list_predictions(
            owners[0].id,
            limit=2,
            offset=2,
            sort_by="target_field",
            sort_order="asc",
        )

        assert first.total == 5
        assert first.has_next
        assert second.has_previous

        assert [p.target_field for p in first.items] == [
            "field_0", "field_1",
        ]

        assert [p.target_field for p in second.items] == [
            "field_2", "field_3",
        ]

    def test_owner_isolation(
        self, repository, owners, datasets
    ):

        for owner, dataset in (
            (owners[0], datasets[0]),
            (owners[1], datasets[2]),
        ):

            create_prediction(
                repository,
                owner,
                dataset,
            )

        assert repository.count_predictions(
            owners[0].id
        ) == 1

        assert repository.count_predictions(
            owners[1].id
        ) == 1

        assert repository.count_predictions(
            owners[0].id,
            dataset_id=datasets[2].id,
        ) == 0


class TestStatistics:

    def test_empty_statistics(
        self, repository, owners
    ):

        result = repository.get_statistics(
            owners[0].id
        )

        assert result["total"] == 0
        assert result["average_confidence"] is None
        assert result["minimum_confidence"] is None
        assert result["maximum_confidence"] is None
        assert result["average_duration_ms"] is None
        assert sum(result["by_status"].values()) == 0
        assert sum(result["by_type"].values()) == 0

    def test_statistics(
        self, repository, owners, datasets, completed
    ):

        pending = create_prediction(
            repository,
            owners[0],
            datasets[0],
            prediction_type="classification",
        )

        result = repository.get_statistics(
            owners[0].id
        )

        assert result["total"] == 2
        assert result["average_confidence"] == pytest.approx(0.9)
        assert result["minimum_confidence"] == pytest.approx(0.9)
        assert result["maximum_confidence"] == pytest.approx(0.9)
        assert result["average_duration_ms"] == 100

        assert result["by_status"]["pending"] == 1
        assert result["by_status"]["completed"] == 1
        assert result["by_type"]["forecasting"] == 1
        assert result["by_type"]["classification"] == 1

    def test_filtered_statistics(
        self, repository, owners, completed
    ):

        result = repository.get_statistics(
            owners[0].id,
            status="pending",
        )

        assert result["total"] == 0

    def test_isolated_statistics(
        self, repository, owners, datasets, completed
    ):

        create_prediction(
            repository,
            owners[1],
            datasets[2],
        )

        result = repository.get_statistics(
            owners[1].id
        )

        assert result["total"] == 1
        assert result["by_status"]["pending"] == 1
        assert result["average_confidence"] is None


class TestSchemaCompatibility:

    def test_summary_response(self, completed):

        result = PredictionResponse.model_validate(
            completed
        ).model_dump()

        assert result["status"] == "completed"

        for field in (
            "input_data",
            "prediction_result",
            "actual_result",
            "model_parameters",
            "metadata_info",
            "metrics",
            "error_message",
        ):
            assert field not in result

    def test_detail_response(self, completed):

        result = PredictionDetailResponse.model_validate(
            completed
        )

        assert result.prediction_result == {"value": 120}

    def test_evaluated_response(
        self, repository, owners, completed
    ):

        result = repository.evaluate(
            completed.id,
            owners[0].id,
            {"value": 125},
        )

        detail = PredictionDetailResponse.model_validate(
            result
        )

        assert detail.actual_result == {"value": 125}

    def test_failed_response(
        self, repository, owners, running
    ):

        result = repository.fail(
            running.id,
            owners[0].id,
            "Test failure",
        )

        detail = PredictionDetailResponse.model_validate(
            result
        )

        assert detail.error_message == "Test failure"


class TestTransactions:

    def test_creation_rollback(
        self, repository, owners, datasets, db_session
    ):

        nested = db_session.begin_nested()

        result = create_prediction(
            repository,
            owners[0],
            datasets[0],
        )

        prediction_id = result.id

        nested.rollback()

        assert repository.get_owned_by_id(
            prediction_id,
            owners[0].id,
        ) is None

    def test_start_rollback(
        self, repository, owners, prediction, db_session
    ):

        nested = db_session.begin_nested()

        repository.start(
            prediction.id,
            owners[0].id,
        )

        nested.rollback()

        db_session.refresh(prediction)

        assert prediction.status == "pending"

    def test_complete_rollback(
        self, repository, owners, running, db_session
    ):

        nested = db_session.begin_nested()

        repository.complete(
            running.id,
            owners[0].id,
            {"value": 120},
        )

        nested.rollback()

        db_session.refresh(running)

        assert running.status == "running"
        assert running.prediction_result is None
        assert running.generated_at is None

    def test_evaluation_rollback(
        self, repository, owners, completed, db_session
    ):

        nested = db_session.begin_nested()

        repository.evaluate(
            completed.id,
            owners[0].id,
            {"value": 125},
        )

        nested.rollback()

        db_session.refresh(completed)

        assert completed.status == "completed"
        assert completed.actual_result is None
        assert completed.evaluated_at is None

    def test_transaction_ownership(
        self, repository, owners, prediction, db_session
    ):

        with (
            patch.object(db_session, "commit") as commit,
            patch.object(db_session, "rollback") as rollback,
        ):

            repository.start(
                prediction.id,
                owners[0].id,
            )

            repository.complete(
                prediction.id,
                owners[0].id,
                {"value": 120},
            )

            repository.evaluate(
                prediction.id,
                owners[0].id,
                {"value": 125},
            )

            commit.assert_not_called()
            rollback.assert_not_called()
