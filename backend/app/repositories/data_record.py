"""Ownership-scoped data record repository."""

import hashlib
import json

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.data_record import DataRecord
from app.models.data_source import DataSource
from app.models.dataset import Dataset
from app.repositories.base import BaseRepository
from app.repositories.dataset import DatasetRepository
from app.repositories.pagination import PageResult
from app.schemas.json_types import (
    SafeJsonObject,
    SafeJsonArray,
)


JSON_OBJECT = TypeAdapter(SafeJsonObject)
JSON_ARRAY = TypeAdapter(SafeJsonArray)


@dataclass(frozen=True, slots=True)
class RecordBatchResult:
    """Result of an idempotent insertion batch."""

    records: tuple[DataRecord, ...]
    total_received: int

    @property
    def accepted_count(self) -> int:
        return len(self.records)

    @property
    def duplicate_count(self) -> int:
        return self.total_received - self.accepted_count

    @property
    def record_ids(self) -> tuple[UUID, ...]:
        return tuple(record.id for record in self.records)


class DataRecordRepository(BaseRepository[DataRecord]):
    """Immutable payload storage and controlled validation updates.

    Owner IDs must originate from trusted application context.
    The caller owns the outer transaction.
    """

    updatable_fields = frozenset()

    sortable_fields = frozenset({
        "id",
        "external_id",
        "validation_status",
        "event_timestamp",
        "ingested_at",
        "created_at",
    })

    validation_statuses = frozenset({
        "pending",
        "valid",
        "invalid",
    })

    def __init__(self, session: Session) -> None:
        super().__init__(session, DataRecord)

    @staticmethod
    def _validate_uuid(value: UUID) -> None:
        if not isinstance(value, UUID):
            raise ValueError("Invalid identifier.")

    @staticmethod
    def _validate_text(
        value: str,
        maximum: int = 255,
    ) -> str:

        if not isinstance(value, str):
            raise ValueError("Invalid text.")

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
    def _validate_timestamp(value: datetime) -> None:

        if (
            not isinstance(value, datetime)
            or value.utcoffset() is None
        ):
            raise ValueError(
                "Timezone-aware timestamp required."
            )

    @staticmethod
    def _validate_payload(value: Any) -> dict:

        if type(value) is not dict:
            raise ValueError("Payload must be a JSON object.")

        try:
            return JSON_OBJECT.validate_python(value)
        except ValueError:
            raise ValueError("Invalid payload.") from None

    @classmethod
    def calculate_payload_hash(cls, payload: dict) -> str:

        validated = cls._validate_payload(payload)

        serialized = json.dumps(
            validated,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )

        return hashlib.sha256(
            serialized.encode("utf-8")
        ).hexdigest()

    @staticmethod
    def _validate_hash(value: str) -> None:

        if (
            not isinstance(value, str)
            or len(value) != 64
            or any(
                character not in "0123456789abcdef"
                for character in value
            )
        ):
            raise ValueError("Invalid SHA-256 payload hash.")

    def _validate_status(self, value: str) -> None:

        if (
            not isinstance(value, str)
            or value not in self.validation_statuses
        ):
            raise ValueError("Invalid validation status.")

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

        return DataRecord.dataset_id.in_(
            owned_datasets
        )

    def _require_owned(
        self,
        record_id: UUID,
        user_id: UUID,
    ) -> DataRecord:

        record = self.get_owned_by_id(
            record_id,
            user_id,
        )

        if record is None:
            raise LookupError("Data record not found.")

        return record

    def get_owned_by_id(
        self,
        record_id: UUID,
        user_id: UUID,
    ) -> DataRecord | None:

        self._validate_uuid(record_id)

        return self.find_one(
            DataRecord.id == record_id,
            self._owner_condition(user_id),
        )

    def record_exists(
        self,
        record_id: UUID,
        user_id: UUID,
    ) -> bool:

        self._validate_uuid(record_id)

        return self.exists_where(
            DataRecord.id == record_id,
            self._owner_condition(user_id),
        )

    def get_by_idempotency_key(
        self,
        user_id: UUID,
        dataset_id: UUID,
        idempotency_key: str,
    ) -> DataRecord | None:

        self._validate_uuid(dataset_id)

        key = self._validate_text(idempotency_key)

        return self.find_one(
            self._owner_condition(user_id),
            DataRecord.dataset_id == dataset_id,
            DataRecord.idempotency_key == key,
        )

    # ========================================================
    # Filtering and pagination
    # ========================================================

    def _build_filters(
        self,
        user_id: UUID,
        *,
        dataset_id: UUID | None = None,
        external_id: str | None = None,
        payload_hash: str | None = None,
        validation_status: str | None = None,
        event_from: datetime | None = None,
        event_to: datetime | None = None,
        ingested_from: datetime | None = None,
        ingested_to: datetime | None = None,
    ) -> list:

        conditions = [
            self._owner_condition(user_id)
        ]

        if dataset_id is not None:

            self._validate_uuid(dataset_id)

            conditions.append(
                DataRecord.dataset_id == dataset_id
            )

        if external_id is not None:

            external_id = self._validate_text(
                external_id
            )

            conditions.append(
                DataRecord.external_id == external_id
            )

        if payload_hash is not None:

            self._validate_hash(payload_hash)

            conditions.append(
                DataRecord.payload_hash == payload_hash
            )

        if validation_status is not None:

            self._validate_status(validation_status)

            conditions.append(
                DataRecord.validation_status
                == validation_status
            )

        ranges = (
            (
                DataRecord.event_timestamp,
                event_from,
                event_to,
            ),
            (
                DataRecord.ingested_at,
                ingested_from,
                ingested_to,
            ),
        )

        for column, lower, upper in ranges:

            if lower is not None:
                self._validate_timestamp(lower)
                conditions.append(column >= lower)

            if upper is not None:
                self._validate_timestamp(upper)
                conditions.append(column <= upper)

            if (
                lower is not None
                and upper is not None
                and lower > upper
            ):
                raise ValueError("Invalid timestamp range.")

        return conditions

    def list_records(
        self,
        user_id: UUID,
        *,
        limit: int = 20,
        offset: int = 0,
        sort_by: str = "ingested_at",
        sort_order: Literal["asc", "desc"] = "desc",
        **filters,
    ) -> PageResult[DataRecord]:

        return self.get_page(
            *self._build_filters(user_id, **filters),
            limit=limit,
            offset=offset,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    def count_records(
        self,
        user_id: UUID,
        **filters,
    ) -> int:

        return self.count_where(
            *self._build_filters(user_id, **filters)
        )

    def find_by_payload_hash(
        self,
        user_id: UUID,
        dataset_id: UUID,
        payload_hash: str,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> PageResult[DataRecord]:

        self._validate_uuid(dataset_id)
        self._validate_hash(payload_hash)

        return self.list_records(
            user_id,
            dataset_id=dataset_id,
            payload_hash=payload_hash,
            limit=limit,
            offset=offset,
        )

    # ========================================================
    # Record preparation
    # ========================================================

    def _prepare_record(
        self,
        dataset_id: UUID,
        data: Mapping[str, Any],
    ) -> dict:

        if not isinstance(data, Mapping):
            raise ValueError("Invalid record data.")

        allowed = {
            "external_id",
            "payload",
            "idempotency_key",
            "event_timestamp",
        }

        if set(data) - allowed:
            raise ValueError("Unsupported record fields.")

        payload = self._validate_payload(
            data.get("payload")
        )

        external_id = data.get("external_id")
        idempotency_key = data.get("idempotency_key")
        event_timestamp = data.get("event_timestamp")

        if external_id is not None:
            self._validate_text(external_id)

        if idempotency_key is not None:
            self._validate_text(idempotency_key)

        if event_timestamp is not None:
            self._validate_timestamp(event_timestamp)

        return {
            "dataset_id": dataset_id,
            "external_id": external_id,
            "payload": payload,
            "payload_hash": self.calculate_payload_hash(
                payload
            ),
            "idempotency_key": idempotency_key,
            "event_timestamp": event_timestamp,
            "validation_status": "pending",
            "validation_errors": [],
        }

    # ========================================================
    # Transaction-safe ingestion
    # ========================================================

    def insert_owned_batch(
        self,
        user_id: UUID,
        dataset_id: UUID,
        records: Sequence[Mapping[str, Any]],
    ) -> RecordBatchResult:

        self._validate_uuid(user_id)
        self._validate_uuid(dataset_id)

        if (
            not isinstance(records, Sequence)
            or isinstance(records, (str, bytes))
            or not 1 <= len(records) <= 1000
        ):
            raise ValueError(
                "Batch must contain 1 to 1000 records."
            )

        dataset_repository = DatasetRepository(
            self.session
        )

        dataset = dataset_repository.get_owned_by_id(
            dataset_id,
            user_id,
        )

        if dataset is None:
            raise LookupError("Dataset not found.")

        prepared = [
            self._prepare_record(dataset_id, data)
            for data in records
        ]

        # A savepoint makes insertion and counter updates
        # atomic without committing the outer transaction.

        with self.session.begin_nested():

            statement = (
                insert(DataRecord)
                .values(prepared)
                .on_conflict_do_nothing(
                    index_elements=[
                        DataRecord.dataset_id,
                        DataRecord.idempotency_key,
                    ]
                )
                .returning(DataRecord)
            )

            inserted = tuple(
                self.session.scalars(statement).all()
            )

            if inserted:

                latest_ingestion = max(
                    record.ingested_at
                    for record in inserted
                )

                dataset_repository.increment_record_count(
                    dataset_id,
                    user_id,
                    len(inserted),
                    ingested_at=latest_ingestion,
                )

        return RecordBatchResult(
            records=inserted,
            total_received=len(records),
        )

    def insert_owned(
        self,
        user_id: UUID,
        dataset_id: UUID,
        data: Mapping[str, Any],
    ) -> DataRecord | None:

        result = self.insert_owned_batch(
            user_id,
            dataset_id,
            [data],
        )

        if not result.records:
            return None

        return result.records[0]

    # ========================================================
    # Validation lifecycle
    # ========================================================

    def update_validation(
        self,
        record_id: UUID,
        user_id: UUID,
        status: str,
        errors: list | None = None,
    ) -> DataRecord:

        record = self._require_owned(
            record_id,
            user_id,
        )

        self._validate_status(status)

        errors = [] if errors is None else errors

        if type(errors) is not list:
            raise ValueError(
                "Validation errors must be a JSON array."
            )

        try:
            validated = JSON_ARRAY.validate_python(
                errors
            )
        except ValueError:
            raise ValueError(
                "Invalid validation errors."
            ) from None

        if status in {"pending", "valid"} and validated:
            raise ValueError(
                "This status cannot contain validation errors."
            )

        if status == "invalid" and not validated:
            raise ValueError(
                "Invalid records require validation errors."
            )

        record.validation_status = status
        record.validation_errors = validated

        self.session.flush()
        self.session.refresh(record)

        return record

    # ========================================================
    # Controlled deletion
    # ========================================================

    def delete_owned(
        self,
        record_id: UUID,
        user_id: UUID,
    ) -> None:

        from sqlalchemy import update

        record = self._require_owned(
            record_id,
            user_id,
        )

        dataset_id = record.dataset_id

        with self.session.begin_nested():

            # Lock the record so concurrent deletion attempts
            # cannot decrement the counter twice.

            locked_record = self.session.scalar(
                select(DataRecord)
                .where(
                    DataRecord.id == record_id,
                    self._owner_condition(user_id),
                )
                .with_for_update()
                .execution_options(
                    populate_existing=True
                )
            )

            if locked_record is None:
                raise LookupError("Data record not found.")

            self.delete(locked_record)

            statement = (
                update(Dataset)
                .where(
                    Dataset.id == dataset_id,
                    Dataset.record_count > 0,
                    Dataset.data_source_id.in_(
                        select(DataSource.id).where(
                            DataSource.user_id == user_id
                        )
                    ),
                )
                .values(
                    record_count=Dataset.record_count - 1
                )
                .returning(Dataset)
                .execution_options(
                    synchronize_session="fetch",
                    populate_existing=True,
                )
            )

            dataset = self.session.scalars(
                statement
            ).one_or_none()

            if dataset is None:
                raise ValueError(
                    "Dataset record counter is inconsistent."
                )
