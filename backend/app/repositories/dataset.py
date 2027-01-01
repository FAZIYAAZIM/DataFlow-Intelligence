"""Ownership-scoped dataset repository."""

from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import or_, select, update, func
from sqlalchemy.orm import Session

from app.models.data_source import DataSource
from app.models.dataset import Dataset
from app.repositories.base import BaseRepository
from app.repositories.pagination import PageResult
from app.schemas.json_types import SafeJsonObject


MAX_BIGINT = 9223372036854775807

JSON_OBJECT = TypeAdapter(SafeJsonObject)


class DatasetRepository(BaseRepository[Dataset]):
    """Dataset operations with inherited ownership.

    Transaction ownership belongs to the caller.
    Owner IDs must originate from trusted application context.
    """

    updatable_fields = frozenset({
        "name",
        "description",
    })

    sortable_fields = frozenset({
        "id",
        "name",
        "record_count",
        "is_active",
        "last_ingested_at",
        "created_at",
        "updated_at",
    })

    def __init__(self, session: Session) -> None:
        super().__init__(session, Dataset)

    @staticmethod
    def _validate_uuid(value: UUID) -> None:
        if not isinstance(value, UUID):
            raise ValueError("Invalid identifier.")

    @staticmethod
    def _validate_text(
        value: str,
        maximum: int,
    ) -> str:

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
    def _validate_json(value: dict) -> dict:

        if type(value) is not dict:
            raise ValueError("Expected a JSON object.")

        try:
            return JSON_OBJECT.validate_python(value)
        except ValueError:
            raise ValueError("Invalid JSON object.") from None

    @staticmethod
    def _validate_count(value: int) -> None:

        if type(value) is not int:
            raise ValueError("Record count must be an integer.")

        if not 0 <= value <= MAX_BIGINT:
            raise ValueError("Record count outside permitted range.")

    def _owner_condition(self, user_id: UUID):

        self._validate_uuid(user_id)

        owned_sources = select(
            DataSource.id
        ).where(
            DataSource.user_id == user_id
        )

        return Dataset.data_source_id.in_(
            owned_sources
        )

    def _require_owned(
        self,
        dataset_id: UUID,
        user_id: UUID,
    ) -> Dataset:

        dataset = self.get_owned_by_id(
            dataset_id,
            user_id,
        )

        if dataset is None:
            raise LookupError("Dataset not found.")

        return dataset

    def get_owned_by_id(
        self,
        dataset_id: UUID,
        user_id: UUID,
    ) -> Dataset | None:

        self._validate_uuid(dataset_id)

        return self.find_one(
            Dataset.id == dataset_id,
            self._owner_condition(user_id),
        )

    def get_active_owned_by_id(
        self,
        dataset_id: UUID,
        user_id: UUID,
    ) -> Dataset | None:

        self._validate_uuid(dataset_id)

        return self.find_one(
            Dataset.id == dataset_id,
            self._owner_condition(user_id),
            Dataset.is_active.is_(True),
        )

    def _build_filters(
        self,
        user_id: UUID,
        *,
        data_source_id: UUID | None = None,
        search: str | None = None,
        is_active: bool | None = None,
        min_record_count: int | None = None,
        max_record_count: int | None = None,
    ) -> list:

        conditions = [
            self._owner_condition(user_id)
        ]

        if data_source_id is not None:

            self._validate_uuid(data_source_id)

            conditions.append(
                Dataset.data_source_id == data_source_id
            )

        if search is not None:

            search = self._validate_text(search, 150)

            conditions.append(
                or_(
                    Dataset.name.icontains(
                        search, autoescape=True
                    ),
                    Dataset.description.icontains(
                        search, autoescape=True
                    ),
                )
            )

        if is_active is not None:

            if type(is_active) is not bool:
                raise ValueError("Invalid active filter.")

            conditions.append(
                Dataset.is_active.is_(is_active)
            )

        if min_record_count is not None:

            self._validate_count(min_record_count)

            conditions.append(
                Dataset.record_count >= min_record_count
            )

        if max_record_count is not None:

            self._validate_count(max_record_count)

            conditions.append(
                Dataset.record_count <= max_record_count
            )

        if (
            min_record_count is not None
            and max_record_count is not None
            and min_record_count > max_record_count
        ):
            raise ValueError("Invalid record count range.")

        return conditions

    def list_datasets(
        self,
        user_id: UUID,
        *,
        data_source_id: UUID | None = None,
        search: str | None = None,
        is_active: bool | None = None,
        min_record_count: int | None = None,
        max_record_count: int | None = None,
        limit: int = 20,
        offset: int = 0,
        sort_by: str = "created_at",
        sort_order: Literal["asc", "desc"] = "desc",
    ) -> PageResult[Dataset]:

        conditions = self._build_filters(
            user_id,
            data_source_id=data_source_id,
            search=search,
            is_active=is_active,
            min_record_count=min_record_count,
            max_record_count=max_record_count,
        )

        return self.get_page(
            *conditions,
            limit=limit,
            offset=offset,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    def search_datasets(
        self,
        user_id: UUID,
        search: str,
        **options,
    ) -> PageResult[Dataset]:

        search = self._validate_text(search, 150)

        return self.list_datasets(
            user_id,
            search=search,
            **options,
        )

    def count_datasets(
        self,
        user_id: UUID,
        **filters,
    ) -> int:

        return self.count_where(
            *self._build_filters(
                user_id,
                **filters,
            )
        )

    def dataset_exists(
        self,
        dataset_id: UUID,
        user_id: UUID,
    ) -> bool:

        self._validate_uuid(dataset_id)

        return self.exists_where(
            Dataset.id == dataset_id,
            self._owner_condition(user_id),
        )

    def name_exists(
        self,
        user_id: UUID,
        data_source_id: UUID,
        name: str,
        *,
        exclude_dataset_id: UUID | None = None,
    ) -> bool:

        self._validate_uuid(data_source_id)

        name = self._validate_text(name, 150)

        conditions = [
            self._owner_condition(user_id),
            Dataset.data_source_id == data_source_id,
            Dataset.name == name,
        ]

        if exclude_dataset_id is not None:

            self._validate_uuid(exclude_dataset_id)

            conditions.append(
                Dataset.id != exclude_dataset_id
            )

        return self.exists_where(*conditions)

    def create_owned(
        self,
        user_id: UUID,
        data_source_id: UUID,
        data: Mapping[str, Any],
    ) -> Dataset:

        self._validate_uuid(user_id)
        self._validate_uuid(data_source_id)

        source = self.session.scalar(
            select(DataSource).where(
                DataSource.id == data_source_id,
                DataSource.user_id == user_id,
            )
        )

        if source is None:
            raise LookupError("Data source not found.")

        allowed = {
            "name",
            "description",
            "schema_definition",
            "metadata_info",
            "is_active",
        }

        if set(data) - allowed:
            raise ValueError("Unsupported dataset fields.")

        values = dict(data)

        values["name"] = self._validate_text(
            values.get("name"), 150
        )

        if (
            "is_active" in values
            and type(values["is_active"]) is not bool
        ):
            raise ValueError("Invalid active state.")

        for field in (
            "schema_definition",
            "metadata_info",
        ):
            if field in values:
                values[field] = self._validate_json(
                    values[field]
                )

        values["data_source_id"] = data_source_id

        return self.create(values)

    def update_owned(
        self,
        dataset_id: UUID,
        user_id: UUID,
        data: Mapping[str, Any],
    ) -> Dataset:

        dataset = self._require_owned(
            dataset_id,
            user_id,
        )

        values = dict(data)

        if "name" in values:
            values["name"] = self._validate_text(
                values["name"], 150
            )

        return self.update(dataset, values)

    def _set_owned_field(
        self,
        dataset_id: UUID,
        user_id: UUID,
        field: str,
        value: Any,
    ) -> Dataset:

        dataset = self._require_owned(
            dataset_id,
            user_id,
        )

        setattr(dataset, field, value)

        self.session.flush()
        self.session.refresh(dataset)

        return dataset

    def update_schema(
        self,
        dataset_id: UUID,
        user_id: UUID,
        schema_definition: dict,
    ) -> Dataset:

        return self._set_owned_field(
            dataset_id,
            user_id,
            "schema_definition",
            self._validate_json(schema_definition),
        )

    def update_metadata(
        self,
        dataset_id: UUID,
        user_id: UUID,
        metadata_info: dict,
    ) -> Dataset:

        return self._set_owned_field(
            dataset_id,
            user_id,
            "metadata_info",
            self._validate_json(metadata_info),
        )

    def activate(
        self,
        dataset_id: UUID,
        user_id: UUID,
    ) -> Dataset:

        return self._set_owned_field(
            dataset_id,
            user_id,
            "is_active",
            True,
        )

    def deactivate(
        self,
        dataset_id: UUID,
        user_id: UUID,
    ) -> Dataset:

        return self._set_owned_field(
            dataset_id,
            user_id,
            "is_active",
            False,
        )

    def increment_record_count(
        self,
        dataset_id: UUID,
        user_id: UUID,
        amount: int,
        *,
        ingested_at: datetime | None = None,
    ) -> Dataset:

        self._validate_uuid(dataset_id)

        if type(amount) is not int:
            raise ValueError("Invalid increment.")

        if not 1 <= amount <= MAX_BIGINT:
            raise ValueError("Invalid increment range.")

        timestamp = (
            ingested_at
            if ingested_at is not None
            else datetime.now(timezone.utc)
        )

        if (
            not isinstance(timestamp, datetime)
            or timestamp.utcoffset() is None
        ):
            raise ValueError(
                "Timezone-aware timestamp required."
            )

        statement = (
            update(Dataset)
            .where(
                Dataset.id == dataset_id,
                self._owner_condition(user_id),
                Dataset.record_count <= MAX_BIGINT - amount,
            )
            .values(
                record_count=Dataset.record_count + amount,
                last_ingested_at=func.greatest(
                    Dataset.last_ingested_at,
                    timestamp,
                ),
            )
            .returning(Dataset)
            .execution_options(
                populate_existing=True,
                synchronize_session="fetch",
            )
        )

        dataset = self.session.scalars(
            statement
        ).one_or_none()

        if dataset is None:

            if not self.dataset_exists(
                dataset_id,
                user_id,
            ):
                raise LookupError("Dataset not found.")

            raise ValueError("Record count overflow.")

        return dataset

    def delete_owned(
        self,
        dataset_id: UUID,
        user_id: UUID,
    ) -> None:

        self.delete(
            self._require_owned(
                dataset_id,
                user_id,
            )
        )
