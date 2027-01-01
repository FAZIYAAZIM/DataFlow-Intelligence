"""Ownership-scoped data source repository."""

from collections.abc import Mapping
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.data_source import DataSource
from app.repositories.base import BaseRepository
from app.repositories.pagination import PageResult


class DataSourceRepository(BaseRepository[DataSource]):
    """Database operations for data sources.

    Owner IDs must originate from trusted application context.
    Transaction ownership belongs to the caller.
    """

    source_types = frozenset({
        "rest_api",
        "database",
        "csv",
        "json",
        "webhook",
        "stream",
        "manual",
    })

    updatable_fields = frozenset({
        "name",
        "description",
    })

    sortable_fields = frozenset({
        "id",
        "name",
        "source_type",
        "is_active",
        "created_at",
        "updated_at",
    })

    def __init__(self, session: Session) -> None:
        super().__init__(session, DataSource)

    @staticmethod
    def _validate_owner(user_id: UUID) -> None:
        if not isinstance(user_id, UUID):
            raise ValueError("Invalid owner identifier.")

    def _require_owned(
        self,
        source_id: UUID,
        user_id: UUID,
    ) -> DataSource:

        source = self.get_owned_by_id(
            source_id,
            user_id,
        )

        if source is None:
            raise LookupError("Data source not found.")

        return source

    # ========================================================
    # Ownership-scoped retrieval
    # ========================================================

    def get_owned_by_id(
        self,
        source_id: UUID,
        user_id: UUID,
    ) -> DataSource | None:

        self._validate_owner(user_id)

        return self.find_one(
            DataSource.id == source_id,
            DataSource.user_id == user_id,
        )

    def get_active_owned_by_id(
        self,
        source_id: UUID,
        user_id: UUID,
    ) -> DataSource | None:

        self._validate_owner(user_id)

        return self.find_one(
            DataSource.id == source_id,
            DataSource.user_id == user_id,
            DataSource.is_active.is_(True),
        )

    # ========================================================
    # Filtering, searching and pagination
    # ========================================================

    def _build_filters(
        self,
        user_id: UUID,
        *,
        search: str | None = None,
        source_type: str | None = None,
        is_active: bool | None = None,
    ) -> list:

        self._validate_owner(user_id)

        conditions = [
            DataSource.user_id == user_id
        ]

        if search is not None:

            if not isinstance(search, str):
                raise ValueError("Invalid search value.")

            search = search.strip()

            if not 1 <= len(search) <= 150:
                raise ValueError("Invalid search length.")

            if "\x00" in search:
                raise ValueError("Invalid search value.")

            try:
                search.encode("utf-8")
            except UnicodeEncodeError:
                raise ValueError(
                    "Invalid search value."
                ) from None

            conditions.append(
                or_(
                    DataSource.name.icontains(
                        search,
                        autoescape=True,
                    ),
                    DataSource.description.icontains(
                        search,
                        autoescape=True,
                    ),
                )
            )

        if source_type is not None:

            if (
                not isinstance(source_type, str)
                or source_type not in self.source_types
            ):
                raise ValueError("Unsupported source type.")

            conditions.append(
                DataSource.source_type == source_type
            )

        if is_active is not None:

            if type(is_active) is not bool:
                raise ValueError(
                    "is_active must be a boolean."
                )

            conditions.append(
                DataSource.is_active.is_(is_active)
            )

        return conditions

    def list_sources(
        self,
        user_id: UUID,
        *,
        search: str | None = None,
        source_type: str | None = None,
        is_active: bool | None = None,
        limit: int = 20,
        offset: int = 0,
        sort_by: str = "created_at",
        sort_order: Literal["asc", "desc"] = "desc",
    ) -> PageResult[DataSource]:

        conditions = self._build_filters(
            user_id,
            search=search,
            source_type=source_type,
            is_active=is_active,
        )

        return self.get_page(
            *conditions,
            limit=limit,
            offset=offset,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    def search_sources(
        self,
        user_id: UUID,
        search: str,
        *,
        source_type: str | None = None,
        is_active: bool | None = None,
        limit: int = 20,
        offset: int = 0,
        sort_by: str = "created_at",
        sort_order: Literal["asc", "desc"] = "desc",
    ) -> PageResult[DataSource]:

        if search is None:
            raise ValueError("Search is required.")

        return self.list_sources(
            user_id,
            search=search,
            source_type=source_type,
            is_active=is_active,
            limit=limit,
            offset=offset,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    def count_sources(
        self,
        user_id: UUID,
        *,
        search: str | None = None,
        source_type: str | None = None,
        is_active: bool | None = None,
    ) -> int:

        return self.count_where(
            *self._build_filters(
                user_id,
                search=search,
                source_type=source_type,
                is_active=is_active,
            )
        )

    def source_exists(
        self,
        source_id: UUID,
        user_id: UUID,
    ) -> bool:

        self._validate_owner(user_id)

        return self.exists_where(
            DataSource.id == source_id,
            DataSource.user_id == user_id,
        )

    # ========================================================
    # Controlled account-scoped mutations
    # ========================================================

    def activate(
        self,
        source_id: UUID,
        user_id: UUID,
    ) -> DataSource:

        source = self._require_owned(
            source_id,
            user_id,
        )

        source.is_active = True

        self.session.flush()
        self.session.refresh(source)

        return source

    def deactivate(
        self,
        source_id: UUID,
        user_id: UUID,
    ) -> DataSource:

        source = self._require_owned(
            source_id,
            user_id,
        )

        source.is_active = False

        self.session.flush()
        self.session.refresh(source)

        return source

    def update_owned(
        self,
        source_id: UUID,
        user_id: UUID,
        data: Mapping[str, Any],
    ) -> DataSource:

        source = self._require_owned(
            source_id,
            user_id,
        )

        return self.update(source, data)

    def update_configuration(
        self,
        source_id: UUID,
        user_id: UUID,
        configuration: dict[str, Any],
    ) -> DataSource:

        from copy import deepcopy

        from pydantic import TypeAdapter
        from app.schemas.json_types import SafeJsonObject

        source = self._require_owned(
            source_id,
            user_id,
        )

        if type(configuration) is not dict:
            raise ValueError(
                "Configuration must be a JSON object."
            )

        try:
            validated = TypeAdapter(
                SafeJsonObject
            ).validate_python(configuration)

        except ValueError:
            raise ValueError(
                "Invalid source configuration."
            ) from None

        source.configuration = deepcopy(validated)

        self.session.flush()
        self.session.refresh(source)

        return source

    def delete_owned(
        self,
        source_id: UUID,
        user_id: UUID,
    ) -> None:

        source = self._require_owned(
            source_id,
            user_id,
        )

        self.delete(source)
