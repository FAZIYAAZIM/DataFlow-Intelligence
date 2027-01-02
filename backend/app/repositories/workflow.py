"""Ownership-scoped workflow repository."""

from collections.abc import Mapping
from copy import deepcopy
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.workflow import Workflow
from app.repositories.base import BaseRepository
from app.repositories.query import validate_uuid
from app.repositories.pagination import PageResult
from app.schemas.json_types import SafeJsonObject
from app.schemas.workflow import WorkflowDefinition


JSON_OBJECT = TypeAdapter(SafeJsonObject)
MAX_INTEGER = 2147483647


class WorkflowVersionConflict(ValueError):
    """The supplied workflow version is stale."""


class WorkflowRepository(BaseRepository[Workflow]):
    """Workflow persistence and controlled configuration changes.

    Owner IDs must originate from trusted application context.
    The caller owns the outer transaction.
    """

    trigger_types = frozenset({
        "manual",
        "schedule",
        "data_ingested",
        "anomaly_detected",
        "webhook",
    })

    statuses = frozenset({
        "draft",
        "active",
        "paused",
        "archived",
    })

    updatable_fields = frozenset()

    configuration_fields = frozenset({
        "name",
        "description",
        "trigger_type",
        "trigger_config",
        "definition",
        "settings",
        "max_retries",
        "timeout_seconds",
    })

    sortable_fields = frozenset({
        "id",
        "name",
        "trigger_type",
        "status",
        "version",
        "last_executed_at",
        "created_at",
        "updated_at",
    })

    def __init__(self, session: Session) -> None:
        super().__init__(session, Workflow)

    @staticmethod
    def _validate_uuid(value: UUID) -> None:
        try:
            validate_uuid(value)
        except ValueError:
            raise ValueError('Invalid identifier.') from None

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
    def _validate_integer(
        value: int,
        minimum: int,
        maximum: int,
    ) -> int:

        if (
            type(value) is not int
            or not minimum <= value <= maximum
        ):
            raise ValueError("Invalid integer value.")

        return value

    @staticmethod
    def _validate_json(value: Any) -> dict:

        if type(value) is not dict:
            raise ValueError("Expected a JSON object.")

        try:
            return JSON_OBJECT.validate_python(value)
        except ValueError:
            raise ValueError("Invalid JSON object.") from None

    @classmethod
    def _validate_definition(cls, value: Any) -> dict:

        value = cls._validate_json(value)

        try:
            definition = WorkflowDefinition.model_validate(
                value
            )
        except ValueError:
            raise ValueError(
                "Invalid workflow definition."
            ) from None

        return definition.model_dump(mode="json")

    def _validate_trigger(self, value: str) -> None:

        if (
            not isinstance(value, str)
            or value not in self.trigger_types
        ):
            raise ValueError("Invalid workflow trigger.")

    def _validate_status(self, value: str) -> None:

        if (
            not isinstance(value, str)
            or value not in self.statuses
        ):
            raise ValueError("Invalid workflow status.")

    # ========================================================
    # Ownership
    # ========================================================

    def _owner_condition(self, user_id: UUID):

        self._validate_uuid(user_id)

        return Workflow.user_id == user_id

    def get_owned_by_id(
        self,
        workflow_id: UUID,
        user_id: UUID,
    ) -> Workflow | None:

        self._validate_uuid(workflow_id)

        return self.find_one(
            Workflow.id == workflow_id,
            self._owner_condition(user_id),
        )

    def get_active_owned_by_id(
        self,
        workflow_id: UUID,
        user_id: UUID,
    ) -> Workflow | None:

        self._validate_uuid(workflow_id)

        return self.find_one(
            Workflow.id == workflow_id,
            self._owner_condition(user_id),
            Workflow.status == "active",
        )

    def _require_owned(
        self,
        workflow_id: UUID,
        user_id: UUID,
        *,
        lock: bool = False,
    ) -> Workflow:

        self._validate_uuid(workflow_id)

        statement = select(Workflow).where(
            Workflow.id == workflow_id,
            self._owner_condition(user_id),
        )

        if lock:
            statement = (
                statement.with_for_update()
                .execution_options(
                    populate_existing=True
                )
            )

        workflow = self.session.scalar(statement)

        if workflow is None:
            raise LookupError("Workflow not found.")

        return workflow

    def workflow_exists(
        self,
        workflow_id: UUID,
        user_id: UUID,
    ) -> bool:

        self._validate_uuid(workflow_id)

        return self.exists_where(
            Workflow.id == workflow_id,
            self._owner_condition(user_id),
        )

    def name_exists(
        self,
        user_id: UUID,
        name: str,
        *,
        exclude_workflow_id: UUID | None = None,
    ) -> bool:

        name = self._validate_text(name, 150)

        conditions = [
            self._owner_condition(user_id),
            Workflow.name == name,
        ]

        if exclude_workflow_id is not None:

            self._validate_uuid(exclude_workflow_id)

            conditions.append(
                Workflow.id != exclude_workflow_id
            )

        return self.exists_where(*conditions)

    # ========================================================
    # Configuration validation
    # ========================================================

    def _prepare_configuration(
        self,
        data: Mapping[str, Any],
        *,
        creating: bool = False,
    ) -> dict:

        if not isinstance(data, Mapping):
            raise ValueError("Invalid workflow data.")

        if set(data) - self.configuration_fields:
            raise ValueError("Unsupported workflow fields.")

        values = dict(data)

        if creating:

            values.setdefault("trigger_type", "manual")
            values.setdefault("trigger_config", {})
            values.setdefault(
                "definition",
                {"nodes": [], "edges": []},
            )
            values.setdefault("settings", {})
            values.setdefault("max_retries", 3)
            values.setdefault("timeout_seconds", 300)

            if "name" not in values:
                raise ValueError("Workflow name required.")

        if not values:
            raise ValueError("Empty workflow update.")

        if "name" in values:

            values["name"] = self._validate_text(
                values["name"],
                150,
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

        if "trigger_type" in values:
            self._validate_trigger(values["trigger_type"])

        for field in ("trigger_config", "settings"):

            if field in values:
                values[field] = self._validate_json(
                    values[field]
                )

        if "definition" in values:

            values["definition"] = (
                self._validate_definition(
                    values["definition"]
                )
            )

        if "max_retries" in values:

            self._validate_integer(
                values["max_retries"],
                0,
                10,
            )

        if "timeout_seconds" in values:

            self._validate_integer(
                values["timeout_seconds"],
                1,
                86400,
            )

        return values

    # ========================================================
    # Creation
    # ========================================================

    def create_owned(
        self,
        user_id: UUID,
        data: Mapping[str, Any],
    ) -> Workflow:

        self._validate_uuid(user_id)

        values = self._prepare_configuration(
            data,
            creating=True,
        )

        values.update({
            "user_id": user_id,
            "status": "draft",
            "version": 1,
        })

        return self.create(values)

    # ========================================================
    # Filtering and pagination
    # ========================================================

    def _build_filters(
        self,
        user_id: UUID,
        *,
        search: str | None = None,
        trigger_type: str | None = None,
        status: str | None = None,
        min_version: int | None = None,
        max_version: int | None = None,
    ) -> list:

        conditions = [
            self._owner_condition(user_id)
        ]

        if search is not None:

            search = self._validate_text(search, 150)

            conditions.append(
                or_(
                    Workflow.name.icontains(
                        search,
                        autoescape=True,
                    ),
                    Workflow.description.icontains(
                        search,
                        autoescape=True,
                    ),
                )
            )

        if trigger_type is not None:

            self._validate_trigger(trigger_type)

            conditions.append(
                Workflow.trigger_type == trigger_type
            )

        if status is not None:

            self._validate_status(status)

            conditions.append(
                Workflow.status == status
            )

        if min_version is not None:

            self._validate_integer(
                min_version,
                1,
                MAX_INTEGER,
            )

            conditions.append(
                Workflow.version >= min_version
            )

        if max_version is not None:

            self._validate_integer(
                max_version,
                1,
                MAX_INTEGER,
            )

            conditions.append(
                Workflow.version <= max_version
            )

        if (
            min_version is not None
            and max_version is not None
            and min_version > max_version
        ):
            raise ValueError("Invalid version range.")

        return conditions

    def list_workflows(
        self,
        user_id: UUID,
        *,
        limit: int = 20,
        offset: int = 0,
        sort_by: str = "created_at",
        sort_order: Literal["asc", "desc"] = "desc",
        **filters,
    ) -> PageResult[Workflow]:

        return self.get_page(
            *self._build_filters(user_id, **filters),
            limit=limit,
            offset=offset,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    def search_workflows(
        self,
        user_id: UUID,
        search: str,
        **options,
    ) -> PageResult[Workflow]:

        search = self._validate_text(search, 150)

        return self.list_workflows(
            user_id,
            search=search,
            **options,
        )

    def count_workflows(
        self,
        user_id: UUID,
        **filters,
    ) -> int:

        return self.count_where(
            *self._build_filters(user_id, **filters)
        )

    # ========================================================
    # Version management
    # ========================================================

    def _check_version(
        self,
        workflow: Workflow,
        expected_version: int,
    ) -> None:

        self._validate_integer(
            expected_version,
            1,
            MAX_INTEGER,
        )

        if workflow.version != expected_version:
            raise WorkflowVersionConflict(
                "Workflow version conflict."
            )

    @staticmethod
    def _increment_version(workflow: Workflow) -> None:

        if workflow.version >= MAX_INTEGER:
            raise ValueError("Workflow version overflow.")

        workflow.version += 1

    def update_owned(
        self,
        workflow_id: UUID,
        user_id: UUID,
        data: Mapping[str, Any],
        *,
        expected_version: int,
    ) -> Workflow:

        values = self._prepare_configuration(data)

        workflow = self._require_owned(
            workflow_id,
            user_id,
            lock=True,
        )

        self._check_version(
            workflow,
            expected_version,
        )

        if workflow.status not in {"draft", "paused"}:
            raise ValueError(
                "Only draft or paused workflows may be edited."
            )

        changed = {
            field: value
            for field, value in values.items()
            if getattr(workflow, field) != value
        }

        if not changed:
            return workflow

        self._increment_version(workflow)

        for field, value in changed.items():
            setattr(workflow, field, value)

        self.session.flush()
        self.session.refresh(workflow)

        return workflow

    def update_definition(
        self,
        workflow_id: UUID,
        user_id: UUID,
        definition: dict,
        *,
        expected_version: int,
    ) -> Workflow:

        return self.update_owned(
            workflow_id,
            user_id,
            {"definition": definition},
            expected_version=expected_version,
        )

    def update_trigger(
        self,
        workflow_id: UUID,
        user_id: UUID,
        trigger_type: str,
        trigger_config: dict,
        *,
        expected_version: int,
    ) -> Workflow:

        return self.update_owned(
            workflow_id,
            user_id,
            {
                "trigger_type": trigger_type,
                "trigger_config": trigger_config,
            },
            expected_version=expected_version,
        )

    def update_settings(
        self,
        workflow_id: UUID,
        user_id: UUID,
        settings: dict,
        *,
        expected_version: int,
    ) -> Workflow:

        return self.update_owned(
            workflow_id,
            user_id,
            {"settings": settings},
            expected_version=expected_version,
        )

    # ========================================================
    # Lifecycle
    # ========================================================

    def _transition(
        self,
        workflow_id: UUID,
        user_id: UUID,
        target: str,
        *,
        expected_version: int,
    ) -> Workflow:

        workflow = self._require_owned(
            workflow_id,
            user_id,
            lock=True,
        )

        self._check_version(
            workflow,
            expected_version,
        )

        if workflow.status == target:
            return workflow

        allowed = {
            "draft": {"active", "archived"},
            "active": {"paused", "archived"},
            "paused": {"active", "archived"},
            "archived": set(),
        }

        if target not in allowed[workflow.status]:
            raise ValueError(
                "Invalid workflow status transition."
            )

        if target == "active":

            definition = self._validate_definition(
                workflow.definition
            )

            if not definition["nodes"]:
                raise ValueError(
                    "Empty workflows cannot be activated."
                )

        self._increment_version(workflow)

        workflow.status = target

        self.session.flush()
        self.session.refresh(workflow)

        return workflow

    def activate(
        self,
        workflow_id: UUID,
        user_id: UUID,
        *,
        expected_version: int,
    ) -> Workflow:

        return self._transition(
            workflow_id,
            user_id,
            "active",
            expected_version=expected_version,
        )

    def pause(
        self,
        workflow_id: UUID,
        user_id: UUID,
        *,
        expected_version: int,
    ) -> Workflow:

        return self._transition(
            workflow_id,
            user_id,
            "paused",
            expected_version=expected_version,
        )

    def archive(
        self,
        workflow_id: UUID,
        user_id: UUID,
        *,
        expected_version: int,
    ) -> Workflow:

        return self._transition(
            workflow_id,
            user_id,
            "archived",
            expected_version=expected_version,
        )

    # ========================================================
    # Cloning and execution tracking
    # ========================================================

    def clone_owned(
        self,
        workflow_id: UUID,
        user_id: UUID,
        name: str,
    ) -> Workflow:

        original = self._require_owned(
            workflow_id,
            user_id,
            lock=True,
        )

        # Trigger credentials and settings are deliberately
        # not copied into a new workflow.

        return self.create_owned(
            user_id,
            {
                "name": name,
                "description": original.description,
                "definition": deepcopy(original.definition),
                "trigger_type": "manual",
                "trigger_config": {},
                "settings": {},
                "max_retries": original.max_retries,
                "timeout_seconds": original.timeout_seconds,
            },
        )

    def mark_executed(
        self,
        workflow_id: UUID,
        user_id: UUID,
        executed_at: datetime,
    ) -> Workflow:

        if (
            not isinstance(executed_at, datetime)
            or executed_at.utcoffset() is None
        ):
            raise ValueError(
                "Timezone-aware timestamp required."
            )

        workflow = self._require_owned(
            workflow_id,
            user_id,
            lock=True,
        )

        if (
            workflow.last_executed_at is None
            or executed_at > workflow.last_executed_at
        ):

            workflow.last_executed_at = executed_at

            self.session.flush()
            self.session.refresh(workflow)

        return workflow

    def delete_owned(
        self,
        workflow_id: UUID,
        user_id: UUID,
        *,
        expected_version: int,
    ) -> None:

        workflow = self._require_owned(
            workflow_id,
            user_id,
            lock=True,
        )

        self._check_version(
            workflow,
            expected_version,
        )

        if workflow.status != "draft":
            raise ValueError(
                "Only draft workflows may be deleted."
            )

        self.delete(workflow)
