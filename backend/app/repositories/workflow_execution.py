"""Ownership-scoped workflow execution persistence."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.workflow import Workflow
from app.models.workflow_execution import WorkflowExecution
from app.repositories.base import BaseRepository
from app.repositories.workflow import WorkflowRepository
from app.schemas.json_types import SafeJsonObject, SafeJsonArray


JSON_OBJECT = TypeAdapter(SafeJsonObject)
JSON_ARRAY = TypeAdapter(SafeJsonArray)

MAX_BIGINT = 9223372036854775807
MAX_INTEGER = 2147483647


class ExecutionStateConflict(ValueError):
    """Execution state or attempt no longer matches."""


class WorkflowExecutionRepository(
    BaseRepository[WorkflowExecution]
):
    """Execution persistence with caller-owned transactions."""

    statuses = frozenset({
        "pending", "running", "completed",
        "retrying", "failed", "cancelled", "timed_out",
    })

    terminal_statuses = frozenset({
        "completed", "failed", "cancelled", "timed_out",
    })

    updatable_fields = frozenset()

    sortable_fields = frozenset({
        "id", "workflow_version", "status", "attempt",
        "duration_ms", "started_at", "finished_at",
        "next_retry_at", "created_at", "updated_at",
    })

    def __init__(self, session: Session):
        super().__init__(session, WorkflowExecution)

    @staticmethod
    def _uuid(value):
        if not isinstance(value, UUID):
            raise ValueError("Invalid identifier.")

    @staticmethod
    def _integer(value, minimum, maximum):
        if (
            type(value) is not int
            or not minimum <= value <= maximum
        ):
            raise ValueError("Invalid integer value.")
        return value

    @staticmethod
    def _text(value, maximum):
        if not isinstance(value, str):
            raise ValueError("Invalid text.")

        value = value.strip()

        if not 1 <= len(value) <= maximum or "\x00" in value:
            raise ValueError("Invalid text.")

        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("Invalid text.") from None

        return value

    @staticmethod
    def _timestamp(value):
        if (
            not isinstance(value, datetime)
            or value.utcoffset() is None
        ):
            raise ValueError("Timezone-aware timestamp required.")

        return value

    @staticmethod
    def _object(value):
        if type(value) is not dict:
            raise ValueError("Expected JSON object.")

        try:
            return JSON_OBJECT.validate_python(value)
        except ValueError:
            raise ValueError("Invalid JSON object.") from None

    @staticmethod
    def _array(value):
        if type(value) is not list:
            raise ValueError("Expected JSON array.")

        try:
            return JSON_ARRAY.validate_python(value)
        except ValueError:
            raise ValueError("Invalid JSON array.") from None

    def _owner_condition(self, user_id):
        self._uuid(user_id)

        return WorkflowExecution.workflow_id.in_(
            select(Workflow.id).where(
                Workflow.user_id == user_id
            )
        )

    def get_owned_by_id(self, execution_id, user_id):
        self._uuid(execution_id)

        return self.find_one(
            WorkflowExecution.id == execution_id,
            self._owner_condition(user_id),
        )

    def execution_exists(self, execution_id, user_id):
        self._uuid(execution_id)

        return self.exists_where(
            WorkflowExecution.id == execution_id,
            self._owner_condition(user_id),
        )

    def _require_owned(self, execution_id, user_id):
        self._uuid(execution_id)

        statement = (
            select(WorkflowExecution)
            .where(
                WorkflowExecution.id == execution_id,
                self._owner_condition(user_id),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        execution = self.session.scalar(statement)

        if execution is None:
            raise LookupError("Execution not found.")

        return execution

    def get_by_idempotency_key(
        self, workflow_id, user_id, key
    ):
        self._uuid(workflow_id)
        key = self._text(key, 255)

        return self.find_one(
            self._owner_condition(user_id),
            WorkflowExecution.workflow_id == workflow_id,
            WorkflowExecution.idempotency_key == key,
        )

    def create_owned(
        self,
        user_id,
        workflow_id,
        *,
        input_data=None,
        trigger_payload=None,
        idempotency_key=None,
    ):
        self._uuid(user_id)
        self._uuid(workflow_id)

        input_data = self._object(
            {} if input_data is None else input_data
        )

        trigger_payload = self._object(
            {} if trigger_payload is None else trigger_payload
        )

        if idempotency_key is not None:
            idempotency_key = self._text(
                idempotency_key, 255
            )

        # Serialize creation against workflow edits and
        # other scoped execution creation requests.
        workflow = self.session.scalar(
            select(Workflow)
            .where(
                Workflow.id == workflow_id,
                Workflow.user_id == user_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if workflow is None:
            raise LookupError("Workflow not found.")

        if idempotency_key is not None:
            existing = self.get_by_idempotency_key(
                workflow_id,
                user_id,
                idempotency_key,
            )

            if existing is not None:
                if (
                    existing.input_data != input_data
                    or existing.trigger_payload != trigger_payload
                ):
                    raise ExecutionStateConflict(
                        "Idempotency key payload conflict."
                    )

                return existing

        if workflow.status != "active":
            raise ValueError(
                "Only active workflows may execute."
            )

        snapshot = {
            "definition": deepcopy(workflow.definition),
            "trigger_config": deepcopy(workflow.trigger_config),
            "settings": deepcopy(workflow.settings),
        }

        return self.create({
            "workflow_id": workflow.id,
            "workflow_version": workflow.version,
            "workflow_snapshot": snapshot,
            "trigger_type": workflow.trigger_type,
            "trigger_payload": trigger_payload,
            "idempotency_key": idempotency_key,
            "status": "pending",
            "attempt": 1,
            "max_retries": workflow.max_retries,
            "timeout_seconds": workflow.timeout_seconds,
            "input_data": input_data,
        })

    def _check_attempt(self, execution, expected_attempt):
        self._integer(expected_attempt, 1, 11)

        if execution.attempt != expected_attempt:
            raise ExecutionStateConflict(
                "Execution attempt conflict."
            )

    def _require_running(
        self, execution_id, user_id, expected_attempt
    ):
        execution = self._require_owned(
            execution_id, user_id
        )

        self._check_attempt(
            execution, expected_attempt
        )

        if execution.status != "running":
            raise ExecutionStateConflict(
                "Execution is not running."
            )

        return execution

    def _save(self, execution):
        self.session.flush()
        self.session.refresh(execution)
        return execution

    def start(
        self, execution_id, user_id, *, expected_attempt
    ):
        execution = self._require_owned(
            execution_id, user_id
        )

        self._check_attempt(
            execution, expected_attempt
        )

        now = datetime.now(timezone.utc)

        if execution.status == "retrying":
            if execution.next_retry_at > now:
                raise ExecutionStateConflict(
                    "Retry is not due."
                )

            if execution.attempt >= execution.max_retries + 1:
                raise ExecutionStateConflict(
                    "Retry limit reached."
                )

            execution.attempt += 1

        elif execution.status != "pending":
            raise ExecutionStateConflict(
                "Execution cannot be started."
            )

        execution.status = "running"
        execution.started_at = now
        execution.next_retry_at = None
        execution.error_message = None
        execution.error_details = {}
        execution.step_results = []
        execution.output_data = {}

        return self._save(execution)

    def update_step_results(
        self,
        execution_id,
        user_id,
        results,
        *,
        expected_attempt,
    ):
        results = self._array(results)

        execution = self._require_running(
            execution_id,
            user_id,
            expected_attempt,
        )

        execution.step_results = results

        return self._save(execution)

    def _finish(self, execution, status):
        now = datetime.now(timezone.utc)

        if execution.started_at is not None:
            now = max(now, execution.started_at)

            execution.duration_ms = (
                (now - execution.started_at)
                // timedelta(milliseconds=1)
            )

        execution.status = status
        execution.finished_at = now
        execution.next_retry_at = None

        if status == "cancelled":
            execution.cancelled_at = now

        return self._save(execution)

    def complete(
        self,
        execution_id,
        user_id,
        output_data,
        *,
        expected_attempt,
    ):
        output_data = self._object(output_data)

        execution = self._require_running(
            execution_id,
            user_id,
            expected_attempt,
        )

        execution.output_data = output_data
        execution.error_message = None
        execution.error_details = {}

        return self._finish(execution, "completed")

    def fail(
        self,
        execution_id,
        user_id,
        error_message,
        *,
        expected_attempt,
        error_details=None,
    ):
        error_message = self._text(error_message, 5000)

        details = self._object(
            {} if error_details is None else error_details
        )

        execution = self._require_running(
            execution_id,
            user_id,
            expected_attempt,
        )

        execution.error_message = error_message
        execution.error_details = details

        return self._finish(execution, "failed")

    def schedule_retry(
        self,
        execution_id,
        user_id,
        retry_at,
        error_message,
        *,
        expected_attempt,
        error_details=None,
    ):
        retry_at = self._timestamp(retry_at)
        error_message = self._text(error_message, 5000)

        details = self._object(
            {} if error_details is None else error_details
        )

        execution = self._require_running(
            execution_id,
            user_id,
            expected_attempt,
        )

        if execution.attempt > execution.max_retries:
            raise ExecutionStateConflict(
                "Retry budget exhausted."
            )

        if retry_at < execution.started_at:
            raise ValueError("Invalid retry timestamp.")

        execution.status = "retrying"
        execution.next_retry_at = retry_at
        execution.error_message = error_message
        execution.error_details = details

        return self._save(execution)

    def cancel(
        self, execution_id, user_id, *, expected_attempt
    ):
        execution = self._require_owned(
            execution_id, user_id
        )

        self._check_attempt(
            execution, expected_attempt
        )

        if execution.status == "cancelled":
            return execution

        if execution.status in self.terminal_statuses:
            raise ExecutionStateConflict(
                "Execution already finished."
            )

        return self._finish(execution, "cancelled")

    def timeout(
        self, execution_id, user_id, *, expected_attempt
    ):
        execution = self._require_running(
            execution_id,
            user_id,
            expected_attempt,
        )

        elapsed = (
            datetime.now(timezone.utc)
            - execution.started_at
        ).total_seconds()

        if elapsed < execution.timeout_seconds:
            raise ExecutionStateConflict(
                "Execution timeout not reached."
            )

        execution.error_message = "Execution timed out."
        execution.error_details = {}

        return self._finish(execution, "timed_out")

    def _build_filters(
        self,
        user_id,
        *,
        workflow_id=None,
        workflow_version=None,
        trigger_type=None,
        status=None,
        min_attempt=None,
        max_attempt=None,
        min_duration_ms=None,
        max_duration_ms=None,
        created_from=None,
        created_to=None,
    ):
        conditions = [self._owner_condition(user_id)]

        if workflow_id is not None:
            self._uuid(workflow_id)
            conditions.append(
                WorkflowExecution.workflow_id == workflow_id
            )

        if workflow_version is not None:
            self._integer(
                workflow_version, 1, MAX_INTEGER
            )
            conditions.append(
                WorkflowExecution.workflow_version
                == workflow_version
            )

        if trigger_type is not None:
            if (
                not isinstance(trigger_type, str)
                or trigger_type not in WorkflowRepository.trigger_types
            ):
                raise ValueError("Invalid trigger type.")

            conditions.append(
                WorkflowExecution.trigger_type == trigger_type
            )

        if status is not None:
            if (
                not isinstance(status, str)
                or status not in self.statuses
            ):
                raise ValueError("Invalid execution status.")

            conditions.append(
                WorkflowExecution.status == status
            )

        for column, lower, upper, minimum, maximum in (
            (
                WorkflowExecution.attempt,
                min_attempt, max_attempt, 1, 11,
            ),
            (
                WorkflowExecution.duration_ms,
                min_duration_ms, max_duration_ms,
                0, MAX_BIGINT,
            ),
        ):
            if lower is not None:
                self._integer(lower, minimum, maximum)
                conditions.append(column >= lower)

            if upper is not None:
                self._integer(upper, minimum, maximum)
                conditions.append(column <= upper)

            if (
                lower is not None
                and upper is not None
                and lower > upper
            ):
                raise ValueError("Invalid filter range.")

        if created_from is not None:
            self._timestamp(created_from)
            conditions.append(
                WorkflowExecution.created_at >= created_from
            )

        if created_to is not None:
            self._timestamp(created_to)
            conditions.append(
                WorkflowExecution.created_at <= created_to
            )

        if (
            created_from is not None
            and created_to is not None
            and created_from > created_to
        ):
            raise ValueError("Invalid timestamp range.")

        return conditions

    def list_executions(
        self,
        user_id,
        *,
        limit=20,
        offset=0,
        sort_by="created_at",
        sort_order="desc",
        **filters,
    ):
        return self.get_page(
            *self._build_filters(user_id, **filters),
            limit=limit,
            offset=offset,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    def count_executions(self, user_id, **filters):
        return self.count_where(
            *self._build_filters(user_id, **filters)
        )

    def list_due_retries(
        self, user_id, *, as_of=None, limit=100
    ):
        timestamp = (
            datetime.now(timezone.utc)
            if as_of is None
            else self._timestamp(as_of)
        )

        return self.find_many(
            self._owner_condition(user_id),
            WorkflowExecution.status == "retrying",
            WorkflowExecution.next_retry_at <= timestamp,
            limit=limit,
            sort_by="next_retry_at",
            sort_order="asc",
        )

    def get_statistics(self, user_id, **filters):
        conditions = self._build_filters(
            user_id, **filters
        )

        columns = [
            func.count().label("total"),
            func.avg(
                WorkflowExecution.duration_ms
            ).label("average_duration_ms"),
        ]

        columns.extend(
            func.count()
            .filter(WorkflowExecution.status == status)
            .label(status)
            for status in sorted(self.statuses)
        )

        row = self.session.execute(
            select(*columns)
            .select_from(WorkflowExecution)
            .where(*conditions)
        ).mappings().one()

        return {
            "total": row["total"],
            "average_duration_ms": (
                float(row["average_duration_ms"])
                if row["average_duration_ms"] is not None
                else None
            ),
            "by_status": {
                status: row[status]
                for status in sorted(self.statuses)
            },
        }
