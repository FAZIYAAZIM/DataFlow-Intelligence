"""Ownership-scoped prediction repository."""

import math

from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.prediction import Prediction
from app.models.dataset import Dataset
from app.models.data_source import DataSource

from app.repositories.base import BaseRepository
from app.repositories.dataset import DatasetRepository
from app.repositories.pagination import PageResult

from app.schemas.json_types import SafeJsonObject
from app.schemas.limits import MAX_BIGINT


JSON_OBJECT = TypeAdapter(SafeJsonObject)


class PredictionStateConflict(ValueError):
    """Invalid prediction lifecycle transition."""


class PredictionRepository(BaseRepository[Prediction]):
    """Store prediction history and control lifecycle transitions.

    Owner identifiers must come from trusted application context.
    The caller owns the outer database transaction.
    """

    prediction_types = frozenset({
        "forecasting",
        "classification",
        "regression",
        "anomaly_risk",
        "trend_prediction",
    })

    statuses = frozenset({
        "pending",
        "running",
        "completed",
        "failed",
        "evaluated",
    })

    terminal_statuses = frozenset({
        "failed",
        "evaluated",
    })

    updatable_fields = frozenset()

    sortable_fields = frozenset({
        "id",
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
    })

    creation_fields = frozenset({
        "prediction_type",
        "target_field",
        "model_name",
        "model_version",
        "algorithm",
        "input_data",
        "model_parameters",
        "metadata_info",
        "prediction_timestamp",
    })

    def __init__(self, session: Session) -> None:
        super().__init__(session, Prediction)

    # ========================================================
    # Validation
    # ========================================================

    @staticmethod
    def _uuid(value: UUID) -> None:
        if not isinstance(value, UUID):
            raise ValueError("Invalid identifier.")

    @staticmethod
    def _text(value: str, maximum: int) -> str:

        if not isinstance(value, str):
            raise ValueError("Invalid text.")

        value = value.strip()

        if not 1 <= len(value) <= maximum:
            raise ValueError("Invalid text length.")

        if "\x00" in value:
            raise ValueError("Invalid text.")

        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("Invalid text.") from None

        return value

    @staticmethod
    def _object(value: Any) -> dict:

        if type(value) is not dict:
            raise ValueError("JSON object required.")

        try:
            return JSON_OBJECT.validate_python(value)
        except ValueError:
            raise ValueError("Invalid JSON object.") from None

    @staticmethod
    def _confidence(value: float) -> float:

        if type(value) not in (int, float):
            raise ValueError("Invalid confidence score.")

        if not 0 <= value <= 1:
            raise ValueError("Confidence outside permitted range.")

        if not math.isfinite(value):
            raise ValueError("Confidence must be finite.")

        return float(value)

    @staticmethod
    def _duration(value: int) -> int:

        if (
            type(value) is not int
            or not 0 <= value <= MAX_BIGINT
        ):
            raise ValueError("Invalid prediction duration.")

        return value

    @staticmethod
    def _timestamp(value: datetime) -> datetime:

        if (
            not isinstance(value, datetime)
            or value.utcoffset() is None
        ):
            raise ValueError("Timezone-aware timestamp required.")

        return value

    def _prediction_type(self, value: str) -> None:

        if (
            not isinstance(value, str)
            or value not in self.prediction_types
        ):
            raise ValueError("Invalid prediction type.")

    def _status(self, value: str) -> None:

        if (
            not isinstance(value, str)
            or value not in self.statuses
        ):
            raise ValueError("Invalid prediction status.")

    # ========================================================
    # Ownership
    # ========================================================

    def _owner_condition(self, user_id: UUID):

        self._uuid(user_id)

        owned_datasets = (
            select(Dataset.id)
            .join(
                DataSource,
                Dataset.data_source_id == DataSource.id,
            )
            .where(DataSource.user_id == user_id)
        )

        return Prediction.dataset_id.in_(owned_datasets)

    def get_owned_by_id(
        self,
        prediction_id: UUID,
        user_id: UUID,
    ) -> Prediction | None:

        self._uuid(prediction_id)

        return self.find_one(
            Prediction.id == prediction_id,
            self._owner_condition(user_id),
        )

    def prediction_exists(
        self,
        prediction_id: UUID,
        user_id: UUID,
    ) -> bool:

        self._uuid(prediction_id)

        return self.exists_where(
            Prediction.id == prediction_id,
            self._owner_condition(user_id),
        )

    def _require_owned(
        self,
        prediction_id: UUID,
        user_id: UUID,
    ) -> Prediction:

        self._uuid(prediction_id)

        statement = (
            select(Prediction)
            .where(
                Prediction.id == prediction_id,
                self._owner_condition(user_id),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        prediction = self.session.scalar(statement)

        if prediction is None:
            raise LookupError("Prediction not found.")

        return prediction

    # ========================================================
    # Creation
    # ========================================================

    def create_owned(
        self,
        user_id: UUID,
        dataset_id: UUID,
        data: Mapping[str, Any],
    ) -> Prediction:

        self._uuid(user_id)
        self._uuid(dataset_id)

        if not isinstance(data, Mapping):
            raise ValueError("Invalid prediction data.")

        if set(data) - self.creation_fields:
            raise ValueError("Unsupported prediction fields.")

        values = dict(data)

        self._prediction_type(
            values.get("prediction_type")
        )

        for field, maximum in (
            ("target_field", 150),
            ("model_name", 150),
            ("model_version", 50),
            ("algorithm", 100),
        ):
            values[field] = self._text(
                values.get(field),
                maximum,
            )

        for field in (
            "input_data",
            "model_parameters",
            "metadata_info",
        ):
            values[field] = self._object(
                values.get(field, {})
            )

        timestamp = values.get("prediction_timestamp")

        if timestamp is not None:
            values["prediction_timestamp"] = (
                self._timestamp(timestamp)
            )

        dataset = DatasetRepository(
            self.session
        ).get_owned_by_id(dataset_id, user_id)

        if dataset is None:
            raise LookupError("Dataset not found.")

        values["dataset_id"] = dataset_id
        values["status"] = "pending"

        return self.create(values)

    # ========================================================
    # Lifecycle
    # ========================================================

    def _save(self, prediction: Prediction) -> Prediction:

        self.session.flush()
        self.session.refresh(prediction)

        return prediction

    def _require_status(
        self,
        prediction_id: UUID,
        user_id: UUID,
        expected_status: str,
    ) -> Prediction:

        prediction = self._require_owned(
            prediction_id,
            user_id,
        )

        if prediction.status != expected_status:
            raise PredictionStateConflict(
                "Invalid prediction status transition."
            )

        return prediction

    def start(
        self,
        prediction_id: UUID,
        user_id: UUID,
    ) -> Prediction:

        prediction = self._require_status(
            prediction_id,
            user_id,
            "pending",
        )

        prediction.status = "running"

        return self._save(prediction)

    def complete(
        self,
        prediction_id: UUID,
        user_id: UUID,
        prediction_result: dict,
        *,
        confidence_score: float | None = None,
        metrics: dict | None = None,
        duration_ms: int | None = None,
    ) -> Prediction:

        result = self._object(prediction_result)

        metrics = self._object(
            {} if metrics is None else metrics
        )

        if confidence_score is not None:
            confidence_score = self._confidence(
                confidence_score
            )

        if duration_ms is not None:
            duration_ms = self._duration(duration_ms)

        prediction = self._require_status(
            prediction_id,
            user_id,
            "running",
        )

        prediction.prediction_result = result
        prediction.confidence_score = confidence_score
        prediction.metrics = metrics
        prediction.duration_ms = duration_ms

        prediction.error_message = None

        prediction.generated_at = max(
            datetime.now(timezone.utc),
            prediction.created_at,
        )

        prediction.status = "completed"

        return self._save(prediction)

    def fail(
        self,
        prediction_id: UUID,
        user_id: UUID,
        error_message: str,
        *,
        duration_ms: int | None = None,
    ) -> Prediction:

        error_message = self._text(
            error_message,
            5000,
        )

        if duration_ms is not None:
            duration_ms = self._duration(duration_ms)

        prediction = self._require_status(
            prediction_id,
            user_id,
            "running",
        )

        prediction.error_message = error_message
        prediction.duration_ms = duration_ms
        prediction.status = "failed"

        return self._save(prediction)

    def evaluate(
        self,
        prediction_id: UUID,
        user_id: UUID,
        actual_result: dict,
        *,
        metrics: dict | None = None,
    ) -> Prediction:

        actual = self._object(actual_result)

        metrics = self._object(
            {} if metrics is None else metrics
        )

        prediction = self._require_status(
            prediction_id,
            user_id,
            "completed",
        )

        if prediction.generated_at is None:
            raise PredictionStateConflict(
                "Prediction generation timestamp missing."
            )

        merged_metrics = {
            **prediction.metrics,
            **metrics,
        }

        prediction.metrics = self._object(merged_metrics)
        prediction.actual_result = actual

        prediction.evaluated_at = max(
            datetime.now(timezone.utc),
            prediction.generated_at,
        )

        prediction.status = "evaluated"

        return self._save(prediction)

    # ========================================================
    # Filtering
    # ========================================================

    def _build_filters(
        self,
        user_id: UUID,
        *,
        dataset_id: UUID | None = None,
        prediction_type: str | None = None,
        status: str | None = None,
        target_field: str | None = None,
        model_name: str | None = None,
        model_version: str | None = None,
        algorithm: str | None = None,
        min_confidence: float | None = None,
        max_confidence: float | None = None,
        min_duration_ms: int | None = None,
        max_duration_ms: int | None = None,
        generated_from: datetime | None = None,
        generated_to: datetime | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
    ) -> list:

        conditions = [
            self._owner_condition(user_id)
        ]

        if dataset_id is not None:
            self._uuid(dataset_id)
            conditions.append(
                Prediction.dataset_id == dataset_id
            )

        if prediction_type is not None:
            self._prediction_type(prediction_type)
            conditions.append(
                Prediction.prediction_type == prediction_type
            )

        if status is not None:
            self._status(status)
            conditions.append(
                Prediction.status == status
            )

        for column, value, maximum in (
            (Prediction.target_field, target_field, 150),
            (Prediction.model_name, model_name, 150),
            (Prediction.model_version, model_version, 50),
            (Prediction.algorithm, algorithm, 100),
        ):
            if value is not None:
                conditions.append(
                    column == self._text(value, maximum)
                )

        ranges = (
            (
                Prediction.confidence_score,
                min_confidence,
                max_confidence,
                self._confidence,
            ),
            (
                Prediction.duration_ms,
                min_duration_ms,
                max_duration_ms,
                self._duration,
            ),
            (
                Prediction.generated_at,
                generated_from,
                generated_to,
                self._timestamp,
            ),
            (
                Prediction.created_at,
                created_from,
                created_to,
                self._timestamp,
            ),
        )

        for column, minimum, maximum, validator in ranges:

            if minimum is not None:
                minimum = validator(minimum)
                conditions.append(column >= minimum)

            if maximum is not None:
                maximum = validator(maximum)
                conditions.append(column <= maximum)

            if (
                minimum is not None
                and maximum is not None
                and minimum > maximum
            ):
                raise ValueError("Invalid prediction filter range.")

        return conditions

    def list_predictions(
        self,
        user_id: UUID,
        *,
        limit: int = 20,
        offset: int = 0,
        sort_by: str = "created_at",
        sort_order: Literal["asc", "desc"] = "desc",
        **filters,
    ) -> PageResult[Prediction]:

        return self.get_page(
            *self._build_filters(user_id, **filters),
            limit=limit,
            offset=offset,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    def count_predictions(
        self,
        user_id: UUID,
        **filters,
    ) -> int:

        return self.count_where(
            *self._build_filters(user_id, **filters)
        )

    # ========================================================
    # Statistical aggregation
    # ========================================================

    def get_statistics(
        self,
        user_id: UUID,
        **filters,
    ) -> dict:

        conditions = self._build_filters(
            user_id,
            **filters,
        )

        statuses = sorted(self.statuses)
        prediction_types = sorted(self.prediction_types)

        columns = [
            func.count().label("total"),

            func.avg(
                Prediction.confidence_score
            ).label("average_confidence"),

            func.min(
                Prediction.confidence_score
            ).label("minimum_confidence"),

            func.max(
                Prediction.confidence_score
            ).label("maximum_confidence"),

            func.avg(
                Prediction.duration_ms
            ).label("average_duration_ms"),
        ]

        columns.extend(
            func.count()
            .filter(Prediction.status == status)
            .label(f"status_{status}")
            for status in statuses
        )

        columns.extend(
            func.count()
            .filter(Prediction.prediction_type == kind)
            .label(f"type_{kind}")
            for kind in prediction_types
        )

        statement = (
            select(*columns)
            .select_from(Prediction)
            .where(*conditions)
        )

        row = self.session.execute(
            statement
        ).mappings().one()

        duration = row["average_duration_ms"]

        return {
            "total": row["total"],

            "average_confidence":
                row["average_confidence"],

            "minimum_confidence":
                row["minimum_confidence"],

            "maximum_confidence":
                row["maximum_confidence"],

            "average_duration_ms":
                float(duration)
                if duration is not None
                else None,

            "by_status": {
                status: row[f"status_{status}"]
                for status in statuses
            },

            "by_type": {
                kind: row[f"type_{kind}"]
                for kind in prediction_types
            },
        }
