"""Workflow execution repository integration tests."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.models.workflow_execution import WorkflowExecution
from app.repositories import (
    BaseRepository,
    UserRepository,
    WorkflowRepository,
    WorkflowExecutionRepository,
    ExecutionStateConflict,
    PageResult,
)


@pytest.fixture
def repository(db_session):
    return WorkflowExecutionRepository(db_session)


@pytest.fixture
def owners(db_session):
    users = UserRepository(db_session)

    return [
        users.create({
            "full_name": f"Owner {i}",
            "email": f"{uuid4().hex}@example.com",
            "hashed_password": "test-only-hash",
        })
        for i in range(2)
    ]


@pytest.fixture
def workflows(db_session, owners):
    repository = WorkflowRepository(db_session)
    results = []

    for owner in owners:
        for index in range(2):
            workflow = repository.create_owned(
                owner.id,
                {
                    "name": f"Workflow {index}",
                    "definition": {
                        "nodes": [
                            {"id": "start", "type": "trigger"}
                        ],
                        "edges": [],
                    },
                    "max_retries": 2,
                    "timeout_seconds": 60,
                },
            )

            repository.activate(
                workflow.id,
                owner.id,
                expected_version=1,
            )

            results.append(workflow)

    return results


@pytest.fixture
def execution(repository, owners, workflows):
    return repository.create_owned(
        owners[0].id,
        workflows[0].id,
        input_data={"value": 100},
    )


@pytest.fixture
def running(repository, owners, execution):
    return repository.start(
        execution.id,
        owners[0].id,
        expected_attempt=1,
    )


def due_time():
    return datetime.now(timezone.utc)


class TestArchitecture:

    def test_inheritance(self):
        assert issubclass(
            WorkflowExecutionRepository,
            BaseRepository,
        )

    def test_model(self, repository):
        assert repository.model is WorkflowExecution

    def test_update_policy(self, repository):
        assert not repository.updatable_fields

    def test_statuses(self, repository):
        assert len(repository.statuses) == 7


class TestCreation:

    def test_defaults(self, execution):
        assert execution.status == "pending"
        assert execution.attempt == 1
        assert execution.max_retries == 2
        assert execution.timeout_seconds == 60
        assert execution.started_at is None
        assert execution.finished_at is None
        assert execution.next_retry_at is None

    def test_snapshot(self, execution, workflows):
        workflow = workflows[0]

        assert execution.workflow_version == workflow.version
        assert execution.workflow_snapshot == {
            "definition": workflow.definition,
            "trigger_config": workflow.trigger_config,
            "settings": workflow.settings,
        }

    def test_snapshot_history(
        self, execution, workflows, owners, db_session
    ):
        repository = WorkflowRepository(db_session)
        workflow = workflows[0]

        repository.pause(
            workflow.id,
            owners[0].id,
            expected_version=2,
        )

        repository.update_definition(
            workflow.id,
            owners[0].id,
            {"nodes": [], "edges": []},
            expected_version=3,
        )

        assert workflow.version == 4
        assert execution.workflow_version == 2
        assert len(
            execution.workflow_snapshot["definition"]["nodes"]
        ) == 1

    def test_inactive_workflow(
        self, repository, owners, workflows, db_session
    ):
        WorkflowRepository(db_session).pause(
            workflows[0].id,
            owners[0].id,
            expected_version=2,
        )

        with pytest.raises(ValueError):
            repository.create_owned(
                owners[0].id,
                workflows[0].id,
            )

    @pytest.mark.parametrize("field", [
        "input_data", "trigger_payload",
    ])
    @pytest.mark.parametrize("value", [
        [], True, "invalid", 123,
        {"value": float("nan")},
        {"value": float("inf")},
        {"value": "bad\x00text"},
        {"value": "\ud800"},
        {123: "invalid"},
        {"value": object()},
    ])
    def test_invalid_json(
        self, repository, owners, workflows, field, value
    ):
        with pytest.raises(ValueError):
            repository.create_owned(
                owners[0].id,
                workflows[0].id,
                **{field: value},
            )

    @pytest.mark.parametrize("key", [
        "", " ", True, 123, [],
        "x" * 256, "bad\x00text", "\ud800",
    ])
    def test_invalid_key(
        self, repository, owners, workflows, key
    ):
        with pytest.raises(ValueError):
            repository.create_owned(
                owners[0].id,
                workflows[0].id,
                idempotency_key=key,
            )


class TestIdempotency:

    def test_duplicate_request(
        self, repository, owners, workflows
    ):
        arguments = {
            "input_data": {"value": 1},
            "idempotency_key": "request-1",
        }

        first = repository.create_owned(
            owners[0].id,
            workflows[0].id,
            **arguments,
        )

        second = repository.create_owned(
            owners[0].id,
            workflows[0].id,
            **arguments,
        )

        assert first.id == second.id
        assert repository.count_executions(
            owners[0].id
        ) == 1

    def test_payload_conflict(
        self, repository, owners, workflows
    ):
        repository.create_owned(
            owners[0].id,
            workflows[0].id,
            idempotency_key="same",
            input_data={"value": 1},
        )

        with pytest.raises(ExecutionStateConflict):
            repository.create_owned(
                owners[0].id,
                workflows[0].id,
                idempotency_key="same",
                input_data={"value": 2},
            )

    def test_key_scoped_to_workflow(
        self, repository, owners, workflows
    ):
        records = [
            repository.create_owned(
                owners[0].id,
                workflow.id,
                idempotency_key="same",
            )
            for workflow in workflows[:2]
        ]

        assert records[0].id != records[1].id

    def test_null_keys_are_independent(
        self, repository, owners, workflows
    ):
        records = [
            repository.create_owned(
                owners[0].id,
                workflows[0].id,
            )
            for _ in range(2)
        ]

        assert records[0].id != records[1].id


class TestOwnership:

    def test_owned_lookup(
        self, repository, owners, execution
    ):
        assert repository.get_owned_by_id(
            execution.id, owners[0].id
        ) is execution

    def test_cross_owner_lookup(
        self, repository, owners, execution
    ):
        assert repository.get_owned_by_id(
            execution.id, owners[1].id
        ) is None

    def test_cross_owner_creation(
        self, repository, owners, workflows
    ):
        with pytest.raises(LookupError):
            repository.create_owned(
                owners[1].id,
                workflows[0].id,
            )

    @pytest.mark.parametrize("method,args", [
        ("start", ()),
        ("complete", ({},)),
        ("fail", ("Failure",)),
        ("cancel", ()),
        ("timeout", ()),
        ("update_step_results", ([],)),
        ("schedule_retry", (due_time(), "Failure")),
    ])
    def test_cross_owner_mutation(
        self, repository, owners, execution, method, args
    ):
        with pytest.raises(LookupError):
            getattr(repository, method)(
                execution.id,
                owners[1].id,
                *args,
                expected_attempt=1,
            )

    @pytest.mark.parametrize("owner", [
        None, "", True, 123, [],
    ])
    def test_invalid_owner(self, repository, owner):
        with pytest.raises(ValueError):
            repository.list_executions(owner)


class TestLifecycle:

    def test_start(self, running):
        assert running.status == "running"
        assert running.started_at is not None
        assert running.attempt == 1

    def test_complete(
        self, repository, owners, running
    ):
        result = repository.complete(
            running.id,
            owners[0].id,
            {"result": 42},
            expected_attempt=1,
        )

        assert result.status == "completed"
        assert result.output_data == {"result": 42}
        assert result.finished_at >= result.started_at
        assert result.duration_ms >= 0

    def test_fail(
        self, repository, owners, running
    ):
        result = repository.fail(
            running.id,
            owners[0].id,
            "Test failure",
            expected_attempt=1,
            error_details={"code": "TEST_ERROR"},
        )

        assert result.status == "failed"
        assert result.error_message == "Test failure"
        assert result.error_details == {
            "code": "TEST_ERROR"
        }

    def test_cancel_pending(
        self, repository, owners, execution
    ):
        result = repository.cancel(
            execution.id,
            owners[0].id,
            expected_attempt=1,
        )

        assert result.status == "cancelled"
        assert result.cancelled_at == result.finished_at
        assert result.started_at is None

    def test_cancel_running(
        self, repository, owners, running
    ):
        result = repository.cancel(
            running.id,
            owners[0].id,
            expected_attempt=1,
        )

        assert result.status == "cancelled"
        assert result.duration_ms >= 0

    def test_timeout(
        self, repository, owners, running, db_session
    ):
        running.started_at = (
            datetime.now(timezone.utc)
            - timedelta(seconds=61)
        )

        db_session.flush()

        result = repository.timeout(
            running.id,
            owners[0].id,
            expected_attempt=1,
        )

        assert result.status == "timed_out"
        assert result.duration_ms >= 60000

    def test_premature_timeout(
        self, repository, owners, running
    ):
        with pytest.raises(ExecutionStateConflict):
            repository.timeout(
                running.id,
                owners[0].id,
                expected_attempt=1,
            )

    def test_step_results(
        self, repository, owners, running
    ):
        results = [
            {"node": "start", "status": "completed"}
        ]

        result = repository.update_step_results(
            running.id,
            owners[0].id,
            results,
            expected_attempt=1,
        )

        assert result.step_results == results

    @pytest.mark.parametrize("method,args", [
        ("complete", ({},)),
        ("fail", ("Failure",)),
        ("timeout", ()),
        ("update_step_results", ([],)),
    ])
    def test_pending_transition_rejected(
        self, repository, owners, execution, method, args
    ):
        with pytest.raises(ExecutionStateConflict):
            getattr(repository, method)(
                execution.id,
                owners[0].id,
                *args,
                expected_attempt=1,
            )

    @pytest.mark.parametrize("method,args", [
        ("start", ()),
        ("complete", ({},)),
        ("fail", ("Failure",)),
        ("cancel", ()),
        ("timeout", ()),
        ("update_step_results", ([],)),
    ])
    def test_terminal_transition_rejected(
        self, repository, owners, running, method, args
    ):
        repository.complete(
            running.id,
            owners[0].id,
            {},
            expected_attempt=1,
        )

        with pytest.raises(ExecutionStateConflict):
            getattr(repository, method)(
                running.id,
                owners[0].id,
                *args,
                expected_attempt=1,
            )


class TestRetries:

    def test_retry_schedule(
        self, repository, owners, running
    ):
        retry_at = due_time() + timedelta(minutes=1)

        result = repository.schedule_retry(
            running.id,
            owners[0].id,
            retry_at,
            "Temporary failure",
            expected_attempt=1,
        )

        assert result.status == "retrying"
        assert result.attempt == 1
        assert result.next_retry_at == retry_at

    def test_retry_not_due(
        self, repository, owners, running
    ):
        repository.schedule_retry(
            running.id,
            owners[0].id,
            due_time() + timedelta(hours=1),
            "Temporary failure",
            expected_attempt=1,
        )

        with pytest.raises(ExecutionStateConflict):
            repository.start(
                running.id,
                owners[0].id,
                expected_attempt=1,
            )

    def test_retry_budget(
        self, repository, owners, running
    ):
        for attempt in (1, 2):
            repository.schedule_retry(
                running.id,
                owners[0].id,
                due_time(),
                "Temporary failure",
                expected_attempt=attempt,
            )

            repository.start(
                running.id,
                owners[0].id,
                expected_attempt=attempt,
            )

            assert running.attempt == attempt + 1

        with pytest.raises(ExecutionStateConflict):
            repository.schedule_retry(
                running.id,
                owners[0].id,
                due_time(),
                "Exhausted",
                expected_attempt=3,
            )

    def test_stale_attempt(
        self, repository, owners, running
    ):
        repository.schedule_retry(
            running.id,
            owners[0].id,
            due_time(),
            "Retry",
            expected_attempt=1,
        )

        repository.start(
            running.id,
            owners[0].id,
            expected_attempt=1,
        )

        with pytest.raises(ExecutionStateConflict):
            repository.complete(
                running.id,
                owners[0].id,
                {},
                expected_attempt=1,
            )

        assert running.attempt == 2
        assert running.status == "running"

    def test_due_retries(
        self, repository, owners, running
    ):
        repository.schedule_retry(
            running.id,
            owners[0].id,
            due_time(),
            "Retry",
            expected_attempt=1,
        )

        assert repository.list_due_retries(
            owners[0].id
        ) == [running]

        assert repository.list_due_retries(
            owners[1].id
        ) == []

    def test_cancel_retry(
        self, repository, owners, running
    ):
        repository.schedule_retry(
            running.id,
            owners[0].id,
            due_time(),
            "Retry",
            expected_attempt=1,
        )

        repository.cancel(
            running.id,
            owners[0].id,
            expected_attempt=1,
        )

        assert running.status == "cancelled"
        assert running.next_retry_at is None

    @pytest.mark.parametrize("attempt", [
        0, -1, 12, True, None, "1", 1.5,
    ])
    def test_invalid_attempt(
        self, repository, owners, execution, attempt
    ):
        with pytest.raises(ValueError):
            repository.start(
                execution.id,
                owners[0].id,
                expected_attempt=attempt,
            )


class TestFiltering:

    @pytest.mark.parametrize("filters,expected", [
        ({}, 1),
        ({"status": "pending"}, 1),
        ({"status": "completed"}, 0),
        ({"workflow_version": 2}, 1),
        ({"workflow_version": 3}, 0),
        ({"trigger_type": "manual"}, 1),
        ({"trigger_type": "schedule"}, 0),
        ({"min_attempt": 1}, 1),
        ({"min_attempt": 2}, 0),
        ({"max_attempt": 1}, 1),
        ({"min_duration_ms": 0}, 0),
    ])
    def test_filters(
        self, repository, owners, execution, filters, expected
    ):
        page = repository.list_executions(
            owners[0].id,
            **filters,
        )

        assert isinstance(page, PageResult)
        assert page.total == expected
        assert len(page.items) == expected

    @pytest.mark.parametrize("filters", [
        {"status": "unknown"},
        {"trigger_type": "unknown"},
        {"workflow_id": "invalid"},
        {"workflow_version": 0},
        {"min_attempt": 0},
        {"max_attempt": 12},
        {"min_attempt": 3, "max_attempt": 1},
        {"min_duration_ms": -1},
        {"max_duration_ms": True},
        {"min_duration_ms": 100, "max_duration_ms": 1},
        {"created_from": datetime(2027, 1, 1)},
        {"created_to": "invalid"},
    ])
    def test_invalid_filters(
        self, repository, owners, filters
    ):
        with pytest.raises(ValueError):
            repository.list_executions(
                owners[0].id,
                **filters,
            )

    @pytest.mark.parametrize("field", [
        "id", "workflow_version", "status", "attempt",
        "duration_ms", "started_at", "finished_at",
        "next_retry_at", "created_at", "updated_at",
    ])
    @pytest.mark.parametrize("order", ["asc", "desc"])
    def test_allowed_sort(
        self, repository, owners, execution, field, order
    ):
        assert repository.list_executions(
            owners[0].id,
            sort_by=field,
            sort_order=order,
        ).items == [execution]

    @pytest.mark.parametrize("field", [
        "workflow_snapshot", "input_data",
        "error_details", "__dict__", "",
    ])
    def test_invalid_sort(
        self, repository, owners, field
    ):
        with pytest.raises(ValueError):
            repository.list_executions(
                owners[0].id,
                sort_by=field,
            )

    def test_pagination(
        self, repository, owners, workflows
    ):
        for _ in range(5):
            repository.create_owned(
                owners[0].id,
                workflows[0].id,
            )

        first = repository.list_executions(
            owners[0].id, limit=2
        )

        second = repository.list_executions(
            owners[0].id, limit=2, offset=2
        )

        assert first.total == second.total == 5
        assert len(first.items) == len(second.items) == 2
        assert not (
            {item.id for item in first.items}
            & {item.id for item in second.items}
        )


class TestStatistics:

    def test_statistics(
        self, repository, owners, running
    ):
        repository.complete(
            running.id,
            owners[0].id,
            {},
            expected_attempt=1,
        )

        result = repository.get_statistics(
            owners[0].id
        )

        assert result["total"] == 1
        assert result["by_status"]["completed"] == 1
        assert result["average_duration_ms"] >= 0

    def test_empty_statistics(
        self, repository, owners
    ):
        result = repository.get_statistics(
            owners[0].id
        )

        assert result["total"] == 0
        assert result["average_duration_ms"] is None
        assert sum(result["by_status"].values()) == 0

    def test_isolated_statistics(
        self, repository, owners, execution
    ):
        assert repository.get_statistics(
            owners[1].id
        )["total"] == 0


class TestTransactions:

    def test_start_rollback(
        self, repository, owners, execution, db_session
    ):
        transaction = db_session.begin_nested()

        repository.start(
            execution.id,
            owners[0].id,
            expected_attempt=1,
        )

        transaction.rollback()

        assert execution.status == "pending"
        assert execution.started_at is None

    def test_complete_rollback(
        self, repository, owners, running, db_session
    ):
        transaction = db_session.begin_nested()

        repository.complete(
            running.id,
            owners[0].id,
            {"result": 1},
            expected_attempt=1,
        )

        transaction.rollback()

        assert running.status == "running"
        assert running.finished_at is None

    def test_create_rollback(
        self, repository, owners, workflows, db_session
    ):
        transaction = db_session.begin_nested()

        execution = repository.create_owned(
            owners[0].id,
            workflows[0].id,
        )

        execution_id = execution.id
        transaction.rollback()

        assert not repository.execution_exists(
            execution_id, owners[0].id
        )

    def test_transaction_ownership(
        self, repository, owners, execution, db_session
    ):
        with (
            patch.object(db_session, "commit") as commit,
            patch.object(db_session, "rollback") as rollback,
        ):
            repository.start(
                execution.id,
                owners[0].id,
                expected_attempt=1,
            )

            repository.complete(
                execution.id,
                owners[0].id,
                {},
                expected_attempt=1,
            )

            commit.assert_not_called()
            rollback.assert_not_called()
