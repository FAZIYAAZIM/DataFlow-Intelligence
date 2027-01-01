"""Integration tests for WorkflowRepository."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import pytest

from sqlalchemy.exc import IntegrityError

from app.models.workflow import Workflow
from app.repositories import (
    BaseRepository,
    PageResult,
    UserRepository,
    WorkflowRepository,
    WorkflowVersionConflict,
)


MAX_INTEGER = 2147483647

GRAPH = {
    "nodes": [
        {"id": "start", "type": "trigger"},
        {"id": "process", "type": "action"},
    ],
    "edges": [
        {"source": "start", "target": "process"},
    ],
}


@pytest.fixture
def repository(db_session):
    return WorkflowRepository(db_session)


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


def create_workflow(repository, owner, **overrides):

    data = {
        "name": f"Workflow {uuid4().hex}",
        "description": "Sensor automation",
        "definition": GRAPH,
    }

    data.update(overrides)

    return repository.create_owned(
        owner.id,
        data,
    )


@pytest.fixture
def workflows(repository, owners):

    definitions = [
        (0, "Alpha", "manual"),
        (0, "Beta", "schedule"),
        (0, "Gamma", "webhook"),
        (0, "Delta", "data_ingested"),
        (0, "Epsilon", "anomaly_detected"),
        (1, "Alpha", "manual"),
    ]

    results = [
        create_workflow(
            repository,
            owners[owner],
            name=name,
            trigger_type=trigger,
        )
        for owner, name, trigger in definitions
    ]

    repository.activate(
        results[1].id,
        owners[0].id,
        expected_version=1,
    )

    repository.activate(
        results[2].id,
        owners[0].id,
        expected_version=1,
    )

    repository.pause(
        results[2].id,
        owners[0].id,
        expected_version=2,
    )

    repository.archive(
        results[3].id,
        owners[0].id,
        expected_version=1,
    )

    return results


class TestArchitecture:

    def test_inheritance(self):
        assert issubclass(
            WorkflowRepository,
            BaseRepository,
        )

    def test_model(self, repository):
        assert repository.model is Workflow

    def test_generic_update_policy(self):
        assert WorkflowRepository.updatable_fields == set()

    def test_trigger_policy(self):
        assert len(WorkflowRepository.trigger_types) == 5

    def test_status_policy(self):
        assert len(WorkflowRepository.statuses) == 4


class TestCreation:

    def test_defaults(self, repository, owners):

        workflow = repository.create_owned(
            owners[0].id,
            {"name": "New workflow"},
        )

        assert workflow.status == "draft"
        assert workflow.version == 1
        assert workflow.trigger_type == "manual"
        assert workflow.trigger_config == {}
        assert workflow.settings == {}
        assert workflow.max_retries == 3
        assert workflow.timeout_seconds == 300
        assert workflow.last_executed_at is None
        assert workflow.definition == {
            "nodes": [],
            "edges": [],
        }

    @pytest.mark.parametrize("trigger", [
        "manual",
        "schedule",
        "data_ingested",
        "anomaly_detected",
        "webhook",
    ])
    def test_valid_trigger(
        self, repository, owners, trigger
    ):

        workflow = create_workflow(
            repository,
            owners[0],
            trigger_type=trigger,
        )

        assert workflow.trigger_type == trigger

    @pytest.mark.parametrize("trigger", [
        None, "", "unknown", "MANUAL", True, 123,
    ])
    def test_invalid_trigger(
        self, repository, owners, trigger
    ):

        with pytest.raises(ValueError):

            create_workflow(
                repository,
                owners[0],
                trigger_type=trigger,
            )

    @pytest.mark.parametrize("name", [
        None, "", " ", True, 123,
        "x" * 151, "bad\x00text", "\ud800",
    ])
    def test_invalid_name(
        self, repository, owners, name
    ):

        with pytest.raises(ValueError):

            create_workflow(
                repository,
                owners[0],
                name=name,
            )

    @pytest.mark.parametrize("field", [
        "id", "user_id", "status", "version",
        "last_executed_at", "created_at",
        "updated_at", "unknown_field",
    ])
    def test_protected_fields(
        self, repository, owners, field
    ):

        with pytest.raises(ValueError):

            create_workflow(
                repository,
                owners[0],
                **{field: "forbidden"},
            )

    @pytest.mark.parametrize("field,values", [
        ("max_retries", 0),
        ("max_retries", 10),
        ("timeout_seconds", 1),
        ("timeout_seconds", 86400),
    ])
    def test_integer_boundaries(
        self, repository, owners, field, values
    ):

        workflow = create_workflow(
            repository,
            owners[0],
            **{field: values},
        )

        assert getattr(workflow, field) == values

    @pytest.mark.parametrize("field,value", [
        ("max_retries", -1),
        ("max_retries", 11),
        ("max_retries", True),
        ("max_retries", 1.5),
        ("max_retries", "3"),
        ("max_retries", None),
        ("timeout_seconds", 0),
        ("timeout_seconds", 86401),
        ("timeout_seconds", False),
        ("timeout_seconds", 1.5),
        ("timeout_seconds", "300"),
        ("timeout_seconds", None),
    ])
    def test_invalid_integer(
        self, repository, owners, field, value
    ):

        with pytest.raises(ValueError):

            create_workflow(
                repository,
                owners[0],
                **{field: value},
            )

    @pytest.mark.parametrize("field", [
        "trigger_config", "settings",
    ])
    @pytest.mark.parametrize("value", [
        None, [], True, "invalid",
        {"value": float("nan")},
        {"value": float("inf")},
        {"value": "bad\x00text"},
        {"value": "\ud800"},
        {123: "invalid"},
        {"value": object()},
    ])
    def test_invalid_json(
        self, repository, owners, field, value
    ):

        with pytest.raises(ValueError):

            create_workflow(
                repository,
                owners[0],
                **{field: value},
            )

    def test_duplicate_name(
        self, repository, owners, db_session
    ):

        create_workflow(
            repository,
            owners[0],
            name="Unique name",
        )

        with pytest.raises(IntegrityError):

            with db_session.begin_nested():

                create_workflow(
                    repository,
                    owners[0],
                    name="Unique name",
                )

    def test_same_name_different_owner(
        self, repository, owners
    ):

        for owner in owners:

            workflow = create_workflow(
                repository,
                owner,
                name="Shared name",
            )

            assert workflow.user_id == owner.id


class TestGraphValidation:

    def test_valid_graph(
        self, repository, owners
    ):

        workflow = create_workflow(
            repository,
            owners[0],
        )

        assert len(workflow.definition["nodes"]) == 2
        assert len(workflow.definition["edges"]) == 1

    @pytest.mark.parametrize("definition", [
        None,
        [],
        True,
        {"nodes": "invalid", "edges": []},
        {"nodes": [], "edges": "invalid"},
        {
            "nodes": [
                {"id": "a", "type": "action"},
                {"id": "a", "type": "action"},
            ],
            "edges": [],
        },
        {
            "nodes": [
                {"id": "a", "type": "action"},
            ],
            "edges": [
                {"source": "a", "target": "missing"},
            ],
        },
        {
            "nodes": [
                {"id": "a", "type": "action"},
            ],
            "edges": [
                {"source": "a", "target": "a"},
            ],
        },
        {
            "nodes": [
                {"id": "a", "type": "action"},
                {"id": "b", "type": "action"},
            ],
            "edges": [
                {"source": "a", "target": "b"},
                {"source": "b", "target": "a"},
            ],
        },
        {
            "nodes": [
                {"id": "a", "type": "action"},
                {"id": "b", "type": "action"},
            ],
            "edges": [
                {"source": "a", "target": "b"},
                {"source": "a", "target": "b"},
            ],
        },
        {
            "nodes": [
                {"id": "invalid id", "type": "action"},
            ],
            "edges": [],
        },
        {
            "nodes": [
                {"id": "a", "type": ""},
            ],
            "edges": [],
        },
        {
            "nodes": [
                {"id": f"node-{i}", "type": "action"}
                for i in range(201)
            ],
            "edges": [],
        },
        {
            "nodes": [],
            "edges": [
                {"source": "a", "target": "b"}
            ] * 1001,
        },
    ])
    def test_invalid_graph(
        self, repository, owners, definition
    ):

        with pytest.raises(ValueError):

            create_workflow(
                repository,
                owners[0],
                definition=definition,
            )


class TestOwnership:

    def test_owned_lookup(
        self, repository, owners, workflows
    ):

        assert repository.get_owned_by_id(
            workflows[0].id,
            owners[0].id,
        ) is workflows[0]

    def test_cross_owner_lookup(
        self, repository, owners, workflows
    ):

        assert repository.get_owned_by_id(
            workflows[5].id,
            owners[0].id,
        ) is None

    def test_missing_lookup(
        self, repository, owners
    ):

        assert repository.get_owned_by_id(
            uuid4(),
            owners[0].id,
        ) is None

    @pytest.mark.parametrize("index,expected", [
        (0, False), (1, True),
        (2, False), (3, False), (5, False),
    ])
    def test_active_lookup(
        self, repository, owners, workflows,
        index, expected,
    ):

        result = repository.get_active_owned_by_id(
            workflows[index].id,
            owners[0].id,
        )

        assert (result is not None) is expected

    @pytest.mark.parametrize("index,expected", [
        (0, True), (4, True), (5, False),
    ])
    def test_exists(
        self, repository, owners, workflows,
        index, expected,
    ):

        assert repository.workflow_exists(
            workflows[index].id,
            owners[0].id,
        ) is expected

    @pytest.mark.parametrize("owner", [
        None, "", True, 123, [],
    ])
    def test_invalid_owner(
        self, repository, owner
    ):

        with pytest.raises(ValueError):
            repository.list_workflows(owner)

    def test_name_exists(
        self, repository, owners, workflows
    ):

        assert repository.name_exists(
            owners[0].id,
            "Alpha",
        )

        assert not repository.name_exists(
            owners[1].id,
            "Beta",
        )

        assert not repository.name_exists(
            owners[0].id,
            "Alpha",
            exclude_workflow_id=workflows[0].id,
        )


class TestFiltering:

    @pytest.mark.parametrize("filters,expected", [
        ({}, 5),
        ({"status": "draft"}, 2),
        ({"status": "active"}, 1),
        ({"status": "paused"}, 1),
        ({"status": "archived"}, 1),
        ({"trigger_type": "manual"}, 1),
        ({"trigger_type": "schedule"}, 1),
        ({"trigger_type": "webhook"}, 1),
        ({"trigger_type": "data_ingested"}, 1),
        ({"trigger_type": "anomaly_detected"}, 1),
        ({"min_version": 2}, 3),
        ({"max_version": 1}, 2),
        ({"min_version": 3}, 1),
        ({"min_version": 2, "max_version": 2}, 2),
        ({"search": "alpha"}, 1),
        ({"search": "sensor"}, 5),
        ({"search": "missing"}, 0),
        ({"status": "active", "trigger_type": "schedule"}, 1),
        ({"status": "active", "trigger_type": "manual"}, 0),
    ])
    def test_filters(
        self, repository, owners, workflows,
        filters, expected,
    ):

        result = repository.list_workflows(
            owners[0].id,
            **filters,
        )

        assert isinstance(result, PageResult)
        assert result.total == expected
        assert len(result.items) == expected
        assert workflows[5] not in result.items

        assert repository.count_workflows(
            owners[0].id,
            **filters,
        ) == expected

    @pytest.mark.parametrize("filters", [
        {"status": "unknown"},
        {"trigger_type": "unknown"},
        {"min_version": 0},
        {"max_version": MAX_INTEGER + 1},
        {"min_version": True},
        {"max_version": 1.5},
        {"min_version": 3, "max_version": 2},
        {"search": ""},
        {"search": "x" * 151},
        {"search": "bad\x00text"},
    ])
    def test_invalid_filters(
        self, repository, owners, filters
    ):

        with pytest.raises(ValueError):

            repository.list_workflows(
                owners[0].id,
                **filters,
            )


class TestSearch:

    @pytest.mark.parametrize("search,expected", [
        ("alpha", 1),
        ("ALPHA", 1),
        ("  Alpha  ", 1),
        ("sensor", 5),
        ("missing", 0),
    ])
    def test_search(
        self, repository, owners, workflows,
        search, expected,
    ):

        assert repository.search_workflows(
            owners[0].id,
            search,
        ).total == expected

    @pytest.mark.parametrize("character", [
        "%", "_", "/",
    ])
    def test_literal_search(
        self, repository, owners, character
    ):

        target = create_workflow(
            repository,
            owners[0],
            name=f"Sensor{character}Value",
        )

        create_workflow(
            repository,
            owners[0],
            name="SensorXValue",
        )

        result = repository.search_workflows(
            owners[0].id,
            f"Sensor{character}Value",
        )

        assert result.items == [target]


class TestSortingAndPagination:

    @pytest.mark.parametrize("field", [
        "id", "name", "trigger_type", "status",
        "version", "created_at", "updated_at",
    ])
    @pytest.mark.parametrize("order", [
        "asc", "desc",
    ])
    def test_sorting(
        self, repository, owners, workflows,
        field, order,
    ):

        result = repository.list_workflows(
            owners[0].id,
            sort_by=field,
            sort_order=order,
        )

        values = [
            getattr(workflow, field)
            for workflow in result.items
        ]

        assert values == sorted(
            values,
            reverse=(order == "desc"),
        )

    @pytest.mark.parametrize("field", [
        "definition", "settings", "trigger_config",
        "user_id", "__dict__", "",
    ])
    def test_invalid_sort(
        self, repository, owners, field
    ):

        with pytest.raises(ValueError):

            repository.list_workflows(
                owners[0].id,
                sort_by=field,
            )

    @pytest.mark.parametrize("limit,offset,expected", [
        (2, 0, 2),
        (2, 2, 2),
        (2, 4, 1),
        (2, 5, 0),
        (100, 0, 5),
    ])
    def test_pagination(
        self, repository, owners, workflows,
        limit, offset, expected,
    ):

        result = repository.list_workflows(
            owners[0].id,
            limit=limit,
            offset=offset,
        )

        assert result.total == 5
        assert len(result.items) == expected

    @pytest.mark.parametrize("options", [
        {"limit": 0},
        {"limit": 101},
        {"limit": True},
        {"offset": -1},
        {"offset": MAX_INTEGER + 1},
        {"sort_order": "ASC"},
    ])
    def test_invalid_pagination(
        self, repository, owners, options
    ):

        with pytest.raises(ValueError):

            repository.list_workflows(
                owners[0].id,
                **options,
            )


class TestVersionManagement:

    @pytest.mark.parametrize("field,value", [
        ("name", "Updated workflow"),
        ("description", "Updated description"),
        ("description", None),
        ("trigger_type", "schedule"),
        ("trigger_config", {"interval": 60}),
        ("settings", {"enabled": True}),
        ("max_retries", 5),
        ("timeout_seconds", 600),
    ])
    def test_versioned_update(
        self, repository, owners, workflows,
        field, value,
    ):

        result = repository.update_owned(
            workflows[0].id,
            owners[0].id,
            {field: value},
            expected_version=1,
        )

        assert result.version == 2
        assert getattr(result, field) == value

    def test_noop_update(
        self, repository, owners, workflows
    ):

        result = repository.update_owned(
            workflows[0].id,
            owners[0].id,
            {"name": "Alpha"},
            expected_version=1,
        )

        assert result.version == 1

    def test_stale_version(
        self, repository, owners, workflows
    ):

        repository.update_owned(
            workflows[0].id,
            owners[0].id,
            {"name": "Updated"},
            expected_version=1,
        )

        with pytest.raises(WorkflowVersionConflict):

            repository.update_owned(
                workflows[0].id,
                owners[0].id,
                {"name": "Stale update"},
                expected_version=1,
            )

        assert workflows[0].name == "Updated"
        assert workflows[0].version == 2

    @pytest.mark.parametrize("version", [
        0, -1, True, None, 1.5,
        "1", MAX_INTEGER + 1,
    ])
    def test_invalid_version(
        self, repository, owners, workflows,
        version,
    ):

        with pytest.raises(ValueError):

            repository.update_owned(
                workflows[0].id,
                owners[0].id,
                {"name": "Updated"},
                expected_version=version,
            )

    @pytest.mark.parametrize("index", [1, 3])
    def test_active_or_archived_edit_rejected(
        self, repository, owners, workflows, index
    ):

        workflow = workflows[index]

        with pytest.raises(ValueError):

            repository.update_owned(
                workflow.id,
                owners[0].id,
                {"name": "Forbidden"},
                expected_version=workflow.version,
            )

    def test_paused_update(
        self, repository, owners, workflows
    ):

        result = repository.update_owned(
            workflows[2].id,
            owners[0].id,
            {"name": "Paused update"},
            expected_version=3,
        )

        assert result.version == 4
        assert result.status == "paused"

    def test_definition_update(
        self, repository, owners, workflows
    ):

        result = repository.update_definition(
            workflows[0].id,
            owners[0].id,
            {"nodes": [], "edges": []},
            expected_version=1,
        )

        assert result.version == 2
        assert result.definition["nodes"] == []

    def test_trigger_update(
        self, repository, owners, workflows
    ):

        result = repository.update_trigger(
            workflows[0].id,
            owners[0].id,
            "schedule",
            {"interval": 60},
            expected_version=1,
        )

        assert result.version == 2
        assert result.trigger_type == "schedule"
        assert result.trigger_config == {"interval": 60}

    def test_settings_update(
        self, repository, owners, workflows
    ):

        result = repository.update_settings(
            workflows[0].id,
            owners[0].id,
            {"enabled": True},
            expected_version=1,
        )

        assert result.version == 2
        assert result.settings == {"enabled": True}

    @pytest.mark.parametrize("field", [
        "id", "user_id", "status", "version",
        "last_executed_at", "created_at",
        "updated_at", "unknown_field",
    ])
    def test_protected_update(
        self, repository, owners, workflows, field
    ):

        with pytest.raises(ValueError):

            repository.update_owned(
                workflows[0].id,
                owners[0].id,
                {field: "forbidden"},
                expected_version=1,
            )

    def test_version_overflow(
        self, repository, owners, workflows,
        db_session,
    ):

        workflow = workflows[0]

        workflow.version = MAX_INTEGER
        db_session.flush()

        with pytest.raises(ValueError):

            repository.update_owned(
                workflow.id,
                owners[0].id,
                {"name": "Overflow"},
                expected_version=MAX_INTEGER,
            )

        assert workflow.name == "Alpha"


class TestLifecycle:

    @pytest.mark.parametrize("index,method,status", [
        (0, "activate", "active"),
        (0, "archive", "archived"),
        (1, "pause", "paused"),
        (1, "archive", "archived"),
        (2, "activate", "active"),
        (2, "archive", "archived"),
    ])
    def test_allowed_transition(
        self, repository, owners, workflows,
        index, method, status,
    ):

        workflow = workflows[index]
        version = workflow.version

        result = getattr(repository, method)(
            workflow.id,
            owners[0].id,
            expected_version=version,
        )

        assert result.status == status
        assert result.version == version + 1

    @pytest.mark.parametrize("index,method", [
        (0, "pause"),
        (3, "activate"),
        (3, "pause"),
    ])
    def test_invalid_transition(
        self, repository, owners, workflows,
        index, method,
    ):

        workflow = workflows[index]

        with pytest.raises(ValueError):

            getattr(repository, method)(
                workflow.id,
                owners[0].id,
                expected_version=workflow.version,
            )

    @pytest.mark.parametrize("index,method", [
        (1, "activate"),
        (2, "pause"),
        (3, "archive"),
    ])
    def test_idempotent_transition(
        self, repository, owners, workflows,
        index, method,
    ):

        workflow = workflows[index]
        version = workflow.version

        result = getattr(repository, method)(
            workflow.id,
            owners[0].id,
            expected_version=version,
        )

        assert result.version == version

    def test_empty_activation_rejected(
        self, repository, owners
    ):

        workflow = repository.create_owned(
            owners[0].id,
            {"name": "Empty"},
        )

        with pytest.raises(ValueError):

            repository.activate(
                workflow.id,
                owners[0].id,
                expected_version=1,
            )

        assert workflow.status == "draft"
        assert workflow.version == 1

    def test_stale_transition(
        self, repository, owners, workflows
    ):

        with pytest.raises(WorkflowVersionConflict):

            repository.pause(
                workflows[1].id,
                owners[0].id,
                expected_version=1,
            )


class TestCloning:

    def test_clone(
        self, repository, owners, workflows
    ):

        original = workflows[1]

        clone = repository.clone_owned(
            original.id,
            owners[0].id,
            "Workflow copy",
        )

        assert clone.id != original.id
        assert clone.user_id == original.user_id
        assert clone.name == "Workflow copy"
        assert clone.status == "draft"
        assert clone.version == 1
        assert clone.definition == original.definition
        assert clone.last_executed_at is None

    def test_clone_configuration_isolation(
        self, repository, owners
    ):

        original = create_workflow(
            repository,
            owners[0],
            trigger_type="webhook",
            trigger_config={"token": "test-only"},
            settings={"credential": "test-only"},
        )

        clone = repository.clone_owned(
            original.id,
            owners[0].id,
            "Independent copy",
        )

        assert clone.trigger_type == "manual"
        assert clone.trigger_config == {}
        assert clone.settings == {}

        assert original.trigger_config == {
            "token": "test-only"
        }

    def test_clone_independent_definition(
        self, repository, owners, workflows
    ):

        original = workflows[0]

        clone = repository.clone_owned(
            original.id,
            owners[0].id,
            "Independent copy",
        )

        repository.update_definition(
            clone.id,
            owners[0].id,
            {"nodes": [], "edges": []},
            expected_version=1,
        )

        assert len(original.definition["nodes"]) == 2
        assert clone.definition["nodes"] == []


class TestExecutionTracking:

    def test_mark_executed(
        self, repository, owners, workflows
    ):

        now = datetime.now(timezone.utc)

        result = repository.mark_executed(
            workflows[1].id,
            owners[0].id,
            now,
        )

        assert result.last_executed_at == now
        assert result.version == 2

    def test_monotonic_timestamp(
        self, repository, owners, workflows
    ):

        now = datetime.now(timezone.utc)

        repository.mark_executed(
            workflows[1].id,
            owners[0].id,
            now,
        )

        repository.mark_executed(
            workflows[1].id,
            owners[0].id,
            now - timedelta(hours=1),
        )

        assert workflows[1].last_executed_at == now

    @pytest.mark.parametrize("value", [
        None, True, 123, "invalid",
        datetime(2027, 1, 1),
    ])
    def test_invalid_timestamp(
        self, repository, owners, workflows, value
    ):

        with pytest.raises(ValueError):

            repository.mark_executed(
                workflows[1].id,
                owners[0].id,
                value,
            )


class TestMutations:

    @pytest.mark.parametrize("method,extra,kwargs", [
        (
            "update_owned",
            ({"name": "Forbidden"},),
            {"expected_version": 1},
        ),
        ("activate", (), {"expected_version": 1}),
        ("pause", (), {"expected_version": 1}),
        ("archive", (), {"expected_version": 1}),
        ("delete_owned", (), {"expected_version": 1}),
        ("clone_owned", ("Forbidden copy",), {}),
        (
            "mark_executed",
            (datetime.now(timezone.utc),),
            {},
        ),
    ])
    def test_cross_owner_mutation(
        self, repository, owners, workflows,
        method, extra, kwargs,
    ):

        with pytest.raises(LookupError):

            getattr(repository, method)(
                workflows[5].id,
                owners[0].id,
                *extra,
                **kwargs,
            )

        assert workflows[5].name == "Alpha"
        assert workflows[5].status == "draft"
        assert workflows[5].version == 1

    def test_delete_draft(
        self, repository, owners, workflows
    ):

        workflow_id = workflows[0].id

        repository.delete_owned(
            workflow_id,
            owners[0].id,
            expected_version=1,
        )

        assert not repository.workflow_exists(
            workflow_id,
            owners[0].id,
        )

    @pytest.mark.parametrize("index", [1, 2, 3])
    def test_non_draft_delete_rejected(
        self, repository, owners, workflows, index
    ):

        workflow = workflows[index]

        with pytest.raises(ValueError):

            repository.delete_owned(
                workflow.id,
                owners[0].id,
                expected_version=workflow.version,
            )

    @pytest.mark.parametrize("field", [
        "name", "definition", "status",
        "version", "settings", "trigger_config",
    ])
    def test_generic_update_rejected(
        self, repository, workflows, field
    ):

        with pytest.raises(ValueError):

            repository.update(
                workflows[0],
                {field: "forbidden"},
            )


class TestTransactions:

    def test_update_rollback(
        self, repository, owners, workflows,
        db_session,
    ):

        transaction = db_session.begin_nested()

        repository.update_owned(
            workflows[0].id,
            owners[0].id,
            {"name": "Temporary"},
            expected_version=1,
        )

        transaction.rollback()

        assert workflows[0].name == "Alpha"
        assert workflows[0].version == 1

    def test_transition_rollback(
        self, repository, owners, workflows,
        db_session,
    ):

        transaction = db_session.begin_nested()

        repository.activate(
            workflows[0].id,
            owners[0].id,
            expected_version=1,
        )

        transaction.rollback()

        assert workflows[0].status == "draft"
        assert workflows[0].version == 1

    def test_clone_rollback(
        self, repository, owners, workflows,
        db_session,
    ):

        transaction = db_session.begin_nested()

        clone = repository.clone_owned(
            workflows[0].id,
            owners[0].id,
            "Temporary clone",
        )

        clone_id = clone.id

        transaction.rollback()

        assert not repository.workflow_exists(
            clone_id,
            owners[0].id,
        )

    def test_delete_rollback(
        self, repository, owners, workflows,
        db_session,
    ):

        workflow_id = workflows[0].id

        transaction = db_session.begin_nested()

        repository.delete_owned(
            workflow_id,
            owners[0].id,
            expected_version=1,
        )

        transaction.rollback()

        assert repository.workflow_exists(
            workflow_id,
            owners[0].id,
        )

    def test_transaction_ownership(
        self, repository, owners, workflows,
        db_session,
    ):

        with (
            patch.object(db_session, "commit") as commit,
            patch.object(db_session, "rollback") as rollback,
        ):

            repository.update_owned(
                workflows[0].id,
                owners[0].id,
                {"name": "Updated"},
                expected_version=1,
            )

            repository.activate(
                workflows[0].id,
                owners[0].id,
                expected_version=2,
            )

            commit.assert_not_called()
            rollback.assert_not_called()
