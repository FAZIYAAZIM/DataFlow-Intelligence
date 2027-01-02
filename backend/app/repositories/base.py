
"""Generic SQLAlchemy repository foundation."""

from collections.abc import Mapping, Sequence
from typing import Any, Generic, Literal, TypeVar
from uuid import UUID

from sqlalchemy import func, inspect, select, true
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.db.base import Base
from app.repositories.pagination import PageResult
from app.repositories.query import (
    validate_pagination,
    validate_sort,
)


ModelType = TypeVar("ModelType", bound=Base)


class BaseRepository(Generic[ModelType]):
    """
    Reusable synchronous SQLAlchemy repository.

    Transaction ownership belongs to the caller.
    Repository methods flush changes but do not
    commit or roll back transactions.
    """

    updatable_fields: frozenset[str] = frozenset()

    sortable_fields: frozenset[str] = frozenset({
        "id",
    })

    # ========================================================
    # Initialization
    # ========================================================

    def __init__(
        self,
        session: Session,
        model: type[ModelType],
    ) -> None:

        self.session = session
        self.model = model

        mapper = inspect(model)

        if len(mapper.primary_key) != 1:
            raise ValueError(
                "BaseRepository requires a single primary key."
            )

        self._primary_key = mapper.primary_key[0]

        self._column_fields = frozenset(
            mapper.column_attrs.keys()
        )

    # ========================================================
    # Create
    # ========================================================

    def create(
        self,
        data: Mapping[str, Any],
    ) -> ModelType:
        """Create and flush a new database record."""

        unknown_fields = (
            set(data) - self._column_fields
        )

        if unknown_fields:
            raise ValueError(
                "Unknown model fields: "
                + ", ".join(sorted(unknown_fields))
            )

        instance = self.model(**dict(data))

        self.session.add(instance)
        self.session.flush()
        self.session.refresh(instance)

        return instance

    # ========================================================
    # Retrieve by primary key
    # ========================================================

    def get_by_id(
        self,
        record_id: UUID,
    ) -> ModelType | None:
        """Retrieve a record by its primary key."""

        return self.session.get(
            self.model,
            record_id,
        )

    # ========================================================
    # Retrieve bounded collection
    # ========================================================

    def get_all(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> list[ModelType]:
        """Retrieve records in primary-key order."""

        return self.find_many(
            limit=limit,
            offset=offset,
            sort_by="id",
            sort_order="asc",
        )

    # ========================================================
    # Update
    # ========================================================

    def update(
        self,
        instance: ModelType,
        data: Mapping[str, Any],
    ) -> ModelType:
        """Update explicitly permitted model fields."""

        self._validate_instance(instance)

        if not data:
            raise ValueError(
                "Update data cannot be empty."
            )

        invalid_fields = (
            set(data)
            - (
                self.updatable_fields
                & self._column_fields
            )
        )

        if invalid_fields:
            raise ValueError(
                "Fields cannot be updated: "
                + ", ".join(sorted(invalid_fields))
            )

        for field, value in data.items():
            setattr(instance, field, value)

        self.session.flush()
        self.session.refresh(instance)

        return instance

    # ========================================================
    # Delete
    # ========================================================

    def delete(
        self,
        instance: ModelType,
    ) -> None:
        """Delete an existing database record."""

        self._validate_instance(instance)

        self.session.delete(instance)
        self.session.flush()

    # ========================================================
    # Count
    # ========================================================

    def count(self) -> int:
        """Count all records for this model."""

        return self.count_where()

    # ========================================================
    # Existence
    # ========================================================

    def exists(
        self,
        record_id: UUID,
    ) -> bool:
        """Check whether a record exists."""

        return self.exists_where(
            self._primary_key == record_id
        )

    # ========================================================
    # Find one
    # ========================================================

    def find_one(
        self,
        *conditions: ColumnElement[bool],
    ) -> ModelType | None:
        """Retrieve at most one matching record."""

        statement = (
            select(self.model)
            .where(*conditions)
        )

        return self.session.scalars(
            statement
        ).one_or_none()

    # ========================================================
    # Find many
    # ========================================================

    def find_many(
        self,
        *conditions: ColumnElement[bool],
        limit: int = 20,
        offset: int = 0,
        sort_by: str = "id",
        sort_order: Literal["asc", "desc"] = "asc",
    ) -> list[ModelType]:
        """Retrieve filtered and sorted records."""

        self._validate_pagination(
            limit,
            offset,
        )

        order_by = self._build_order_by(
            sort_by,
            sort_order,
        )

        statement = (
            select(self.model)
            .where(*conditions)
            .order_by(*order_by)
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(
                statement
            ).all()
        )

    # ========================================================
    # Filtered count
    # ========================================================

    def count_where(
        self,
        *conditions: ColumnElement[bool],
    ) -> int:
        """Count records matching conditions."""

        statement = (
            select(func.count())
            .select_from(self.model)
            .where(*conditions)
        )

        return self.session.execute(
            statement
        ).scalar_one()

    # ========================================================
    # Filtered existence
    # ========================================================

    def exists_where(
        self,
        *conditions: ColumnElement[bool],
    ) -> bool:
        """Check whether matching records exist."""

        statement = select(
            select(self._primary_key)
            .where(*conditions)
            .exists()
        )

        return bool(
            self.session.execute(
                statement
            ).scalar_one()
        )

    # ========================================================
    # Pagination
    # ========================================================

    def get_page(
        self,
        *conditions: ColumnElement[bool],
        limit: int = 20,
        offset: int = 0,
        sort_by: str = "id",
        sort_order: Literal["asc", "desc"] = "asc",
    ) -> PageResult[ModelType]:
        """Retrieve a page and count from one SQL snapshot."""

        self._validate_pagination(limit, offset)

        order_by = self._build_order_by(
            sort_by,
            sort_order,
        )

        total_query = (
            select(func.count().label("total"))
            .select_from(self.model)
            .where(*conditions)
            .subquery()
        )

        page_query = (
            select(
                self._primary_key.label("page_id"),
                func.row_number().over(
                    order_by=order_by
                ).label("page_position"),
            )
            .where(*conditions)
            .order_by(*order_by)
            .offset(offset)
            .limit(limit)
            .subquery()
        )

        statement = (
            select(
                self.model,
                total_query.c.total,
            )
            .select_from(total_query)
            .outerjoin(page_query, true())
            .outerjoin(
                self.model,
                self._primary_key == page_query.c.page_id,
            )
            .order_by(page_query.c.page_position)
        )

        rows = self.session.execute(statement).all()

        total = int(rows[0][1])

        items = [
            row[0]
            for row in rows
            if row[0] is not None
        ]

        return PageResult(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
        )

    # ========================================================
    # Bulk insertion
    # ========================================================

    def add_all(
        self,
        records: Sequence[Mapping[str, Any]],
    ) -> list[ModelType]:
        """Insert multiple records in one transaction."""

        if not 1 <= len(records) <= 1000:
            raise ValueError(
                "Batch must contain between 1 and 1000 records."
            )

        instances: list[ModelType] = []

        for data in records:

            unknown_fields = (
                set(data) - self._column_fields
            )

            if unknown_fields:
                raise ValueError(
                    "Unknown model fields: "
                    + ", ".join(
                        sorted(unknown_fields)
                    )
                )

            instances.append(
                self.model(**dict(data))
            )

        self.session.add_all(instances)
        self.session.flush()

        return instances

    # ========================================================
    # Pagination validation
    # ========================================================

    @staticmethod
    def _validate_pagination(
        limit: int,
        offset: int,
    ) -> None:
        """Validate pagination boundaries."""
        validate_pagination(limit, offset)

    # ========================================================
    # Secure sorting
    # ========================================================

    def _build_order_by(
        self,
        sort_by: str,
        sort_order: Literal["asc", "desc"],
    ) -> list[ColumnElement[Any]]:
        """Build allowlisted, deterministic sorting."""

        validate_sort(
            sort_by,
            sort_order,
            self.sortable_fields & self._column_fields,
        )

        column = getattr(
            self.model,
            sort_by,
        )

        if sort_order == "asc":
            ordering = column.asc().nulls_last()
        else:
            ordering = column.desc().nulls_last()

        order_by = [ordering]

        primary_key_name = inspect(
            self.model
        ).get_property_by_column(
            self._primary_key
        ).key

        if sort_by != primary_key_name:
            order_by.append(
                self._primary_key.asc()
            )

        return order_by

    # ========================================================
    # Instance validation
    # ========================================================

    def _validate_instance(
        self,
        instance: ModelType,
    ) -> None:
        """Require a persistent instance in this session."""

        if not isinstance(instance, self.model):
            raise TypeError(
                "Instance does not match repository model."
            )

        state = inspect(instance)

        if (
            state.session is not self.session
            or not state.persistent
            or instance in self.session.deleted
        ):
            raise ValueError(
                "Instance must be persistent in the "
                "repository session."
            )
