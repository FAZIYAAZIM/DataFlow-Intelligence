"""Ownership-scoped anomaly repository."""

import math

from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.models.anomaly import Anomaly
from app.models.data_record import DataRecord
from app.models.data_source import DataSource
from app.models.dataset import Dataset
from app.repositories.base import BaseRepository
from app.repositories.dataset import DatasetRepository
from app.repositories.pagination import PageResult
from app.schemas.json_types import SafeJsonObject


JSON_OBJECT = TypeAdapter(SafeJsonObject)


class AnomalyRepository(BaseRepository[Anomaly]):
    """Anomaly storage and controlled lifecycle management.

    Owner identifiers must originate from trusted application
    context. The caller owns the outer transaction.
    """

    severities = frozenset({
        "low",
        "medium",
        "high",
        "critical",
    })

    statuses = frozenset({
        "open",
        "acknowledged",
        "resolved",
        "dismissed",
    })

    terminal_statuses = frozenset({
        "resolved",
        "dismissed",
    })

    updatable_fields = frozenset({
        "title",
        "description",
    })

    sortable_fields = frozenset({
        "id",
        "anomaly_score",
        "severity",
        "status",
        "detected_at",
        "created_at",
        "updated_at",
    })

    def __init__(self, session: Session) -> None:
        super().__init__(session, Anomaly)

    @staticmethod
    def _validate_uuid(value: UUID) -> None:

        if not isinstance(value, UUID):
            raise ValueError("Invalid identifier.")

    @staticmethod
    def _validate_text(
        value: str,
        maximum: int,
        *,
        allow_empty: bool = False,
    ) -> str:

        if not isinstance(value, str):
            raise ValueError("Invalid text.")

        value = value.strip()

        minimum = 0 if allow_empty else 1

        if not minimum <= len(value) <= maximum:
            raise ValueError("Invalid text length.")

        if "\x00" in value:
            raise ValueError("Invalid text.")

        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("Invalid text.") from None

        return value

    @staticmethod
    def _validate_score(value: float) -> float:

        if type(value) not in (int, float):
            raise ValueError("Invalid anomaly score.")

        if not 0 <= value <= 1:
            raise ValueError("Score outside permitted range.")

        if not math.isfinite(value):
            raise ValueError("Score must be finite.")

        return float(value)

    @staticmethod
    def _validate_timestamp(value: datetime) -> None:

        if (
            not isinstance(value, datetime)
            or value.utcoffset() is None
        ):
            raise ValueError(
                "Timezone-aware timestamp required."
            )

    @staticmethod
    def _validate_details(value: Any) -> dict:

        if type(value) is not dict:
            raise ValueError("Details must be a JSON object.")

        try:
            return JSON_OBJECT.validate_python(value)
        except ValueError:
            raise ValueError("Invalid anomaly details.") from None

    def _validate_severity(self, value: str) -> None:

        if (
            not isinstance(value, str)
            or value not in self.severities
        ):
            raise ValueError("Invalid severity.")

    def _validate_status(self, value: str) -> None:

        if (
            not isinstance(value, str)
            or value not in self.statuses
        ):
            raise ValueError("Invalid anomaly status.")

    # ========================================================
    # Ownership
    # ========================================================

    def _owner_condition(self, user_id: UUID):

        self._validate_uuid(user_id)

        owned_datasets = (
            select(Dataset.id)
            .join(
                DataSource,
                Dataset.data_source_id == DataSource.id,
            )
            .where(DataSource.user_id == user_id)
        )

        return Anomaly.dataset_id.in_(owned_datasets)

    def get_owned_by_id(
        self,
        anomaly_id: UUID,
        user_id: UUID,
    ) -> Anomaly | None:

        self._validate_uuid(anomaly_id)

        return self.find_one(
            Anomaly.id == anomaly_id,
            self._owner_condition(user_id),
        )

    def _require_owned(
        self,
        anomaly_id: UUID,
        user_id: UUID,
    ) -> Anomaly:

        anomaly = self.get_owned_by_id(
            anomaly_id,
            user_id,
        )

        if anomaly is None:
            raise LookupError("Anomaly not found.")

        return anomaly

    def anomaly_exists(
        self,
        anomaly_id: UUID,
        user_id: UUID,
    ) -> bool:

        self._validate_uuid(anomaly_id)

        return self.exists_where(
            Anomaly.id == anomaly_id,
            self._owner_condition(user_id),
        )

    # ========================================================
    # Creation
    # ========================================================

    def create_owned(
        self,
        user_id: UUID,
        dataset_id: UUID,
        data: Mapping[str, Any],
    ) -> Anomaly:

        self._validate_uuid(user_id)
        self._validate_uuid(dataset_id)

        dataset = DatasetRepository(
            self.session
        ).get_owned_by_id(dataset_id, user_id)

        if dataset is None:
            raise LookupError("Dataset not found.")

        if not isinstance(data, Mapping):
            raise ValueError("Invalid anomaly data.")

        allowed = {
            "data_record_id",
            "anomaly_type",
            "algorithm",
            "anomaly_score",
            "severity",
            "title",
            "description",
            "details",
        }

        if set(data) - allowed:
            raise ValueError("Unsupported anomaly fields.")

        values = dict(data)

        for field, maximum in (
            ("anomaly_type", 50),
            ("algorithm", 100),
            ("title", 200),
        ):
            values[field] = self._validate_text(
                values.get(field),
                maximum,
            )

        values["anomaly_score"] = self._validate_score(
            values.get("anomaly_score")
        )

        self._validate_severity(
            values.get("severity")
        )

        description = values.get("description")

        if description is not None:
            values["description"] = self._validate_text(
                description,
                5000,
                allow_empty=True,
            )

        values["details"] = self._validate_details(
            values.get("details", {})
        )

        record_id = values.get("data_record_id")

        if record_id is not None:

            self._validate_uuid(record_id)

            record_exists = self.session.scalar(
                select(
                    select(DataRecord.id)
                    .where(
                        DataRecord.id == record_id,
                        DataRecord.dataset_id == dataset_id,
                    )
                    .exists()
                )
            )

            if not record_exists:
                raise LookupError("Data record not found.")

        values["dataset_id"] = dataset_id
        values["status"] = "open"

        return self.create(values)

    # ========================================================
    # Filtering
    # ========================================================

    def _build_filters(
        self,
        user_id: UUID,
        *,
        dataset_id: UUID | None = None,
        data_record_id: UUID | None = None,
        anomaly_type: str | None = None,
        algorithm: str | None = None,
        severity: str | None = None,
        status: str | None = None,
        min_score: float | None = None,
        max_score: float | None = None,
        detected_from: datetime | None = None,
        detected_to: datetime | None = None,
        search: str | None = None,
    ) -> list:

        conditions = [
            self._owner_condition(user_id)
        ]

        for column, value in (
            (Anomaly.dataset_id, dataset_id),
            (Anomaly.data_record_id, data_record_id),
        ):
            if value is not None:

                self._validate_uuid(value)

                conditions.append(column == value)

        for column, value, maximum in (
            (Anomaly.anomaly_type, anomaly_type, 50),
            (Anomaly.algorithm, algorithm, 100),
        ):
            if value is not None:

                value = self._validate_text(
                    value,
                    maximum,
                )

                conditions.append(column == value)

        if severity is not None:

            self._validate_severity(severity)

            conditions.append(
                Anomaly.severity == severity
            )

        if status is not None:

            self._validate_status(status)

            conditions.append(
                Anomaly.status == status
            )

        if min_score is not None:

            min_score = self._validate_score(min_score)

            conditions.append(
                Anomaly.anomaly_score >= min_score
            )

        if max_score is not None:

            max_score = self._validate_score(max_score)

            conditions.append(
                Anomaly.anomaly_score <= max_score
            )

        if (
            min_score is not None
            and max_score is not None
            and min_score > max_score
        ):
            raise ValueError("Invalid score range.")

        if detected_from is not None:

            self._validate_timestamp(detected_from)

            conditions.append(
                Anomaly.detected_at >= detected_from
            )

        if detected_to is not None:

            self._validate_timestamp(detected_to)

            conditions.append(
                Anomaly.detected_at <= detected_to
            )

        if (
            detected_from is not None
            and detected_to is not None
            and detected_from > detected_to
        ):
            raise ValueError("Invalid timestamp range.")

        if search is not None:

            search = self._validate_text(search, 200)

            conditions.append(
                or_(
                    Anomaly.title.icontains(
                        search,
                        autoescape=True,
                    ),
                    Anomaly.description.icontains(
                        search,
                        autoescape=True,
                    ),
                )
            )

        return conditions

    # ========================================================
    # Semantic severity sorting
    # ========================================================

    def _build_order_by(
        self,
        sort_by: str,
        sort_order: Literal["asc", "desc"],
    ) -> list:

        if sort_by != "severity":
            return super()._build_order_by(
                sort_by,
                sort_order,
            )

        if sort_order not in ("asc", "desc"):
            raise ValueError("Invalid sort order.")

        severity_rank = case(
            {
                "low": 1,
                "medium": 2,
                "high": 3,
                "critical": 4,
            },
            value=Anomaly.severity,
            else_=0,
        )

        ordering = (
            severity_rank.asc()
            if sort_order == "asc"
            else severity_rank.desc()
        )

        return [
            ordering,
            Anomaly.id.asc(),
        ]

    def list_anomalies(
        self,
        user_id: UUID,
        *,
        limit: int = 20,
        offset: int = 0,
        sort_by: str = "detected_at",
        sort_order: Literal["asc", "desc"] = "desc",
        **filters,
    ) -> PageResult[Anomaly]:

        return self.get_page(
            *self._build_filters(user_id, **filters),
            limit=limit,
            offset=offset,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    def search_anomalies(
        self,
        user_id: UUID,
        search: str,
        **options,
    ) -> PageResult[Anomaly]:

        search = self._validate_text(search, 200)

        return self.list_anomalies(
            user_id,
            search=search,
            **options,
        )

    def count_anomalies(
        self,
        user_id: UUID,
        **filters,
    ) -> int:

        return self.count_where(
            *self._build_filters(user_id, **filters)
        )

    # ========================================================
    # Statistics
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

        severity_names = (
            "low", "medium", "high", "critical"
        )

        status_names = (
            "open", "acknowledged",
            "resolved", "dismissed",
        )

        columns = [
            func.count().label("total"),
            func.avg(
                Anomaly.anomaly_score
            ).label("average_score"),
            func.min(
                Anomaly.anomaly_score
            ).label("minimum_score"),
            func.max(
                Anomaly.anomaly_score
            ).label("maximum_score"),
        ]

        columns.extend(
            func.count()
            .filter(Anomaly.severity == severity)
            .label(f"severity_{severity}")
            for severity in severity_names
        )

        columns.extend(
            func.count()
            .filter(Anomaly.status == status)
            .label(f"status_{status}")
            for status in status_names
        )

        statement = (
            select(*columns)
            .select_from(Anomaly)
            .where(*conditions)
        )

        row = self.session.execute(
            statement
        ).mappings().one()

        return {
            "total": row["total"],
            "average_score": row["average_score"],
            "minimum_score": row["minimum_score"],
            "maximum_score": row["maximum_score"],
            "by_severity": {
                severity: row[f"severity_{severity}"]
                for severity in severity_names
            },
            "by_status": {
                status: row[f"status_{status}"]
                for status in status_names
            },
        }

    # ========================================================
    # Controlled updates
    # ========================================================

    def update_owned(
        self,
        anomaly_id: UUID,
        user_id: UUID,
        data: Mapping[str, Any],
    ) -> Anomaly:

        anomaly = self._require_owned(
            anomaly_id,
            user_id,
        )

        values = dict(data)

        if "title" in values:

            values["title"] = self._validate_text(
                values["title"],
                200,
            )

        if (
            "description" in values
            and values["description"] is not None
        ):

            values["description"] = self._validate_text(
                values["description"],
                5000,
                allow_empty=True,
            )

        return self.update(anomaly, values)

    def _transition(
        self,
        anomaly_id: UUID,
        user_id: UUID,
        target_status: str,
    ) -> Anomaly:

        self._validate_uuid(anomaly_id)
        self._validate_status(target_status)

        allowed_transitions = {
            "open": {
                "acknowledged",
                "resolved",
                "dismissed",
            },
            "acknowledged": {
                "resolved",
                "dismissed",
            },
            "resolved": set(),
            "dismissed": set(),
        }

        statement = (
            select(Anomaly)
            .where(
                Anomaly.id == anomaly_id,
                self._owner_condition(user_id),
            )
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        anomaly = self.session.scalar(statement)

        if anomaly is None:
            raise LookupError("Anomaly not found.")

        if anomaly.status == target_status:
            return anomaly

        if target_status not in allowed_transitions[
            anomaly.status
        ]:
            raise ValueError(
                "Invalid anomaly status transition."
            )

        timestamp = max(
            datetime.now(timezone.utc),
            anomaly.detected_at,
            anomaly.acknowledged_at
            or anomaly.detected_at,
        )

        if target_status == "acknowledged":
            anomaly.acknowledged_at = timestamp

        if target_status == "resolved":
            anomaly.resolved_at = timestamp

        anomaly.status = target_status

        self.session.flush()
        self.session.refresh(anomaly)

        return anomaly

    def acknowledge(
        self,
        anomaly_id: UUID,
        user_id: UUID,
    ) -> Anomaly:

        return self._transition(
            anomaly_id,
            user_id,
            "acknowledged",
        )

    def resolve(
        self,
        anomaly_id: UUID,
        user_id: UUID,
    ) -> Anomaly:

        return self._transition(
            anomaly_id,
            user_id,
            "resolved",
        )

    def dismiss(
        self,
        anomaly_id: UUID,
        user_id: UUID,
    ) -> Anomaly:

        return self._transition(
            anomaly_id,
            user_id,
            "dismissed",
        )

    def delete_owned(
        self,
        anomaly_id: UUID,
        user_id: UUID,
    ) -> None:

        self.delete(
            self._require_owned(
                anomaly_id,
                user_id,
            )
        )
