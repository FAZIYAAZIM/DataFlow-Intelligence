
import uuid
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.models import Workflow
from app.schemas import (
    WorkflowCreate,
    WorkflowUpdate,
    WorkflowDefinition,
    WorkflowNode,
    WorkflowEdge,
    WorkflowStatus,
    WorkflowStatusUpdate,
    WorkflowTriggerType,
    WorkflowResponse,
    WorkflowFilter,
    WorkflowListResponse,
    PaginationMeta,
)


@pytest.fixture
def graph_data():
    return {
        "nodes": [
            {"id": "trigger_1", "type": "trigger"},
            {"id": "condition_1", "type": "condition"},
            {"id": "action_1", "type": "generate_report"},
        ],
        "edges": [
            {"source": "trigger_1", "target": "condition_1"},
            {
                "source": "condition_1",
                "target": "action_1",
                "condition": True,
            },
        ],
    }


@pytest.fixture
def workflow_data(graph_data):
    return {
        "name": "Sales Monitoring",
        "description": "Monitor unusual sales activity",
        "trigger_type": "anomaly_detected",
        "trigger_config": {"minimum_score": 0.8},
        "definition": graph_data,
        "settings": {"notifications": True},
        "max_retries": 3,
        "timeout_seconds": 300,
    }


# ============================================================
# Workflow node tests
# ============================================================


class TestWorkflowNode:

    def test_valid_node(self):
        node = WorkflowNode(
            id="trigger_1",
            type="trigger",
        )

        assert node.id == "trigger_1"
        assert node.type == "trigger"

    @pytest.mark.parametrize(
        "identifier",
        ["a", "node-1", "node_1", "A" * 100],
    )
    def test_valid_identifiers(self, identifier):
        node = WorkflowNode(id=identifier, type="action")

        assert node.id == identifier

    @pytest.mark.parametrize(
        "identifier",
        ["", " ", "node 1", "node.1", "node/1", "A" * 101],
    )
    def test_invalid_identifiers(self, identifier):
        with pytest.raises(ValidationError):
            WorkflowNode(id=identifier, type="action")

    @pytest.mark.parametrize(
        "node_type",
        ["", "   ", None, "A" * 101],
    )
    def test_invalid_node_type(self, node_type):
        with pytest.raises(ValidationError):
            WorkflowNode(id="node_1", type=node_type)

    def test_extra_json_configuration(self):
        node = WorkflowNode(
            id="condition_1",
            type="condition",
            field="anomaly_score",
            operator="gte",
            value=0.8,
        )

        data = node.model_dump()

        assert data["field"] == "anomaly_score"
        assert data["operator"] == "gte"
        assert data["value"] == 0.8

    def test_non_json_extra_rejected(self):
        with pytest.raises(ValidationError):
            WorkflowNode(
                id="node_1",
                type="action",
                configuration=object(),
            )


# ============================================================
# Workflow edge tests
# ============================================================


class TestWorkflowEdge:

    def test_valid_edge(self):
        edge = WorkflowEdge(
            source="node_1",
            target="node_2",
        )

        assert edge.source == "node_1"
        assert edge.target == "node_2"
        assert edge.condition is None

    @pytest.mark.parametrize(
        "condition",
        [None, True, False, "success", {"score": 0.8}],
    )
    def test_valid_conditions(self, condition):
        edge = WorkflowEdge(
            source="node_1",
            target="node_2",
            condition=condition,
        )

        assert edge.condition == condition

    def test_self_connection_rejected(self):
        with pytest.raises(ValidationError):
            WorkflowEdge(
                source="node_1",
                target="node_1",
            )

    @pytest.mark.parametrize(
        "field",
        ["source", "target"],
    )
    def test_missing_endpoint(self, field):
        data = {
            "source": "node_1",
            "target": "node_2",
        }

        data.pop(field)

        with pytest.raises(ValidationError):
            WorkflowEdge(**data)


# ============================================================
# Workflow graph validation tests
# ============================================================


class TestWorkflowDefinition:

    def test_empty_definition(self):
        definition = WorkflowDefinition()

        assert definition.nodes == []
        assert definition.edges == []

    def test_valid_graph(self, graph_data):
        definition = WorkflowDefinition(**graph_data)

        assert len(definition.nodes) == 3
        assert len(definition.edges) == 2

    def test_duplicate_node_ids(self, graph_data):
        graph_data["nodes"].append(
            {"id": "trigger_1", "type": "action"}
        )

        with pytest.raises(ValidationError):
            WorkflowDefinition(**graph_data)

    @pytest.mark.parametrize(
        "source, target",
        [
            ("unknown", "action_1"),
            ("trigger_1", "unknown"),
        ],
    )
    def test_unknown_node_reference(
        self, graph_data, source, target
    ):
        graph_data["edges"].append(
            {"source": source, "target": target}
        )

        with pytest.raises(ValidationError):
            WorkflowDefinition(**graph_data)

    def test_duplicate_edges(self, graph_data):
        graph_data["edges"].append(
            {
                "source": "trigger_1",
                "target": "condition_1",
            }
        )

        with pytest.raises(ValidationError):
            WorkflowDefinition(**graph_data)

    def test_direct_cycle(self):
        with pytest.raises(ValidationError):
            WorkflowDefinition(
                nodes=[
                    {"id": "a", "type": "action"},
                    {"id": "b", "type": "action"},
                ],
                edges=[
                    {"source": "a", "target": "b"},
                    {"source": "b", "target": "a"},
                ],
            )

    def test_indirect_cycle(self, graph_data):
        graph_data["edges"].append(
            {
                "source": "action_1",
                "target": "trigger_1",
            }
        )

        with pytest.raises(ValidationError):
            WorkflowDefinition(**graph_data)

    def test_parallel_branches(self):
        definition = WorkflowDefinition(
            nodes=[
                {"id": "a", "type": "trigger"},
                {"id": "b", "type": "action"},
                {"id": "c", "type": "action"},
                {"id": "d", "type": "action"},
            ],
            edges=[
                {"source": "a", "target": "b"},
                {"source": "a", "target": "c"},
                {"source": "b", "target": "d"},
                {"source": "c", "target": "d"},
            ],
        )

        assert len(definition.edges) == 4

    def test_disconnected_draft_allowed(self):
        definition = WorkflowDefinition(
            nodes=[
                {"id": "a", "type": "trigger"},
                {"id": "b", "type": "action"},
            ],
        )

        assert len(definition.nodes) == 2

    @pytest.mark.parametrize("count", [1, 100, 200])
    def test_valid_node_limits(self, count):
        definition = WorkflowDefinition(
            nodes=[
                {"id": f"node_{i}", "type": "action"}
                for i in range(count)
            ]
        )

        assert len(definition.nodes) == count

    def test_node_limit_exceeded(self):
        with pytest.raises(ValidationError):
            WorkflowDefinition(
                nodes=[
                    {"id": f"node_{i}", "type": "action"}
                    for i in range(201)
                ]
            )

    @pytest.mark.parametrize("count", [1000, 1001])
    def test_edge_limit(self, count):
        nodes = [
            {"id": f"node_{i}", "type": "action"}
            for i in range(50)
        ]

        edges = [
            {
                "source": f"node_{i}",
                "target": f"node_{j}",
            }
            for i in range(50)
            for j in range(i + 1, 50)
        ][:count]

        if count == 1000:
            definition = WorkflowDefinition(
                nodes=nodes,
                edges=edges,
            )

            assert len(definition.edges) == count

        else:
            with pytest.raises(ValidationError):
                WorkflowDefinition(
                    nodes=nodes,
                    edges=edges,
                )

    def test_default_isolation(self):
        first = WorkflowDefinition()
        second = WorkflowDefinition()

        first.nodes.append(
            WorkflowNode(id="a", type="action")
        )

        assert second.nodes == []


# ============================================================
# Workflow creation tests
# ============================================================


class TestWorkflowCreate:

    def test_valid_creation(self, workflow_data):
        workflow = WorkflowCreate(**workflow_data)

        assert workflow.name == "Sales Monitoring"
        assert len(workflow.definition.nodes) == 3
        assert workflow.max_retries == 3

    def test_defaults(self):
        workflow = WorkflowCreate(name="New Workflow")

        assert workflow.trigger_type == WorkflowTriggerType.MANUAL
        assert workflow.trigger_config == {}
        assert workflow.settings == {}
        assert workflow.definition.nodes == []
        assert workflow.max_retries == 3
        assert workflow.timeout_seconds == 300

    def test_name_whitespace_removed(self, workflow_data):
        workflow_data["name"] = "  Sales Monitoring  "

        workflow = WorkflowCreate(**workflow_data)

        assert workflow.name == "Sales Monitoring"

    @pytest.mark.parametrize(
        "trigger_type",
        [
            "manual",
            "schedule",
            "data_ingested",
            "anomaly_detected",
            "webhook",
        ],
    )
    def test_valid_trigger_types(
        self, workflow_data, trigger_type
    ):
        workflow_data["trigger_type"] = trigger_type

        workflow = WorkflowCreate(**workflow_data)

        assert workflow.trigger_type == WorkflowTriggerType(
            trigger_type
        )

    @pytest.mark.parametrize(
        "field, value",
        [
            ("name", ""),
            ("name", "   "),
            ("name", None),
            ("name", "A" * 151),
            ("description", "A" * 5001),
            ("trigger_type", "unknown"),
            ("trigger_config", None),
            ("trigger_config", []),
            ("settings", None),
            ("settings", {"invalid": object()}),
            ("definition", None),
            ("definition", []),
            ("max_retries", -1),
            ("max_retries", 11),
            ("max_retries", True),
            ("max_retries", "3"),
            ("timeout_seconds", 0),
            ("timeout_seconds", 86401),
            ("timeout_seconds", True),
            ("timeout_seconds", "300"),
        ],
    )
    def test_invalid_creation(
        self, workflow_data, field, value
    ):
        workflow_data[field] = value

        with pytest.raises(ValidationError):
            WorkflowCreate(**workflow_data)

    @pytest.mark.parametrize("retries", [0, 3, 10])
    def test_retry_boundaries(self, workflow_data, retries):
        workflow_data["max_retries"] = retries

        workflow = WorkflowCreate(**workflow_data)

        assert workflow.max_retries == retries

    @pytest.mark.parametrize("timeout", [1, 300, 86400])
    def test_timeout_boundaries(self, workflow_data, timeout):
        workflow_data["timeout_seconds"] = timeout

        workflow = WorkflowCreate(**workflow_data)

        assert workflow.timeout_seconds == timeout

    @pytest.mark.parametrize(
        "field, value",
        [
            ("id", uuid.uuid4()),
            ("user_id", uuid.uuid4()),
            ("status", "active"),
            ("version", 10),
            ("last_executed_at", None),
            ("created_at", "2027-01-01T00:00:00Z"),
            ("updated_at", "2027-01-01T00:00:00Z"),
        ],
    )
    def test_server_controlled_fields(
        self, workflow_data, field, value
    ):
        workflow_data[field] = value

        with pytest.raises(ValidationError):
            WorkflowCreate(**workflow_data)

    def test_configuration_hidden_from_repr(self):
        workflow = WorkflowCreate(
            name="Test Workflow",
            trigger_config={"secret": "example-secret"},
            settings={"token": "example-token"},
        )

        assert "example-secret" not in repr(workflow)
        assert "example-token" not in repr(workflow)


# ============================================================
# Workflow update tests
# ============================================================


class TestWorkflowUpdate:

    def test_name_update(self):
        update = WorkflowUpdate(name="Updated Workflow")

        assert update.model_dump(exclude_unset=True) == {
            "name": "Updated Workflow"
        }

    def test_clear_description(self):
        update = WorkflowUpdate(description=None)

        assert update.model_dump(exclude_unset=True) == {
            "description": None
        }

    def test_definition_update(self, graph_data):
        update = WorkflowUpdate(definition=graph_data)

        assert len(update.definition.nodes) == 3

    def test_retry_update(self):
        update = WorkflowUpdate(max_retries=5)

        assert update.max_retries == 5

    def test_timeout_update(self):
        update = WorkflowUpdate(timeout_seconds=600)

        assert update.timeout_seconds == 600

    def test_configuration_update(self):
        update = WorkflowUpdate(
            trigger_config={"interval": 60},
            settings={"notifications": False},
        )

        assert update.trigger_config["interval"] == 60

    @pytest.mark.parametrize(
        "data",
        [
            {},
            {"name": None},
            {"name": ""},
            {"definition": None},
            {"settings": None},
            {"trigger_config": None},
            {"trigger_type": None},
            {"max_retries": None},
            {"max_retries": -1},
            {"max_retries": 11},
            {"timeout_seconds": None},
            {"timeout_seconds": 0},
            {"status": "active"},
            {"version": 2},
            {"user_id": uuid.uuid4()},
        ],
    )
    def test_invalid_updates(self, data):
        with pytest.raises(ValidationError):
            WorkflowUpdate(**data)


# ============================================================
# Workflow status update tests
# ============================================================


class TestWorkflowStatusUpdate:

    @pytest.mark.parametrize(
        "status",
        ["active", "paused", "archived"],
    )
    def test_valid_status_targets(self, status):
        update = WorkflowStatusUpdate(status=status)

        assert update.status == WorkflowStatus(status)

    @pytest.mark.parametrize(
        "status",
        ["draft", "unknown", "", None, "ACTIVE"],
    )
    def test_invalid_status_targets(self, status):
        with pytest.raises(ValidationError):
            WorkflowStatusUpdate(status=status)

    def test_extra_fields_rejected(self):
        with pytest.raises(ValidationError):
            WorkflowStatusUpdate(
                status="active",
                version=2,
            )


# ============================================================
# ORM response fixture
# ============================================================


@pytest.fixture
def orm_workflow(graph_data):
    now = datetime.now(timezone.utc)

    return Workflow(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        name="Sales Monitoring",
        description="Monitor sales",
        trigger_type="anomaly_detected",
        trigger_config={"secret": "example-secret"},
        definition=graph_data,
        settings={"token": "example-token"},
        status="draft",
        version=1,
        max_retries=3,
        timeout_seconds=300,
        last_executed_at=None,
        created_at=now,
        updated_at=now,
    )


# ============================================================
# Workflow response tests
# ============================================================


class TestWorkflowResponse:

    def test_orm_serialization(self, orm_workflow):
        response = WorkflowResponse.model_validate(
            orm_workflow
        )

        assert response.id == orm_workflow.id
        assert response.status == WorkflowStatus.DRAFT

    def test_response_fields(self, orm_workflow):
        response = WorkflowResponse.model_validate(
            orm_workflow
        )

        assert set(response.model_dump()) == {
            "id",
            "user_id",
            "name",
            "description",
            "trigger_type",
            "status",
            "version",
            "max_retries",
            "timeout_seconds",
            "last_executed_at",
            "created_at",
            "updated_at",
        }

    def test_sensitive_configuration_excluded(
        self, orm_workflow
    ):
        response = WorkflowResponse.model_validate(
            orm_workflow
        )

        data = response.model_dump()

        assert "trigger_config" not in data
        assert "definition" not in data
        assert "settings" not in data

        serialized = response.model_dump_json()

        assert "example-secret" not in serialized
        assert "example-token" not in serialized

    @pytest.mark.parametrize(
        "status",
        ["draft", "active", "paused", "archived"],
    )
    def test_valid_statuses(self, orm_workflow, status):
        orm_workflow.status = status

        response = WorkflowResponse.model_validate(
            orm_workflow
        )

        assert response.status == WorkflowStatus(status)

    @pytest.mark.parametrize(
        "field, value",
        [
            ("version", 0),
            ("max_retries", -1),
            ("max_retries", 11),
            ("timeout_seconds", 0),
            ("timeout_seconds", 86401),
            ("status", "unknown"),
            ("trigger_type", "unknown"),
        ],
    )
    def test_invalid_response_fields(
        self, orm_workflow, field, value
    ):
        setattr(orm_workflow, field, value)

        with pytest.raises(ValidationError):
            WorkflowResponse.model_validate(orm_workflow)

    @pytest.mark.parametrize(
        "field",
        ["created_at", "updated_at", "last_executed_at"],
    )
    def test_naive_timestamps(self, orm_workflow, field):
        setattr(
            orm_workflow,
            field,
            datetime(2027, 1, 1),
        )

        with pytest.raises(ValidationError):
            WorkflowResponse.model_validate(orm_workflow)


# ============================================================
# Workflow filtering tests
# ============================================================


class TestWorkflowFilter:

    def test_defaults(self):
        filters = WorkflowFilter()

        assert filters.limit == 20
        assert filters.offset == 0
        assert filters.sort_by == "created_at"

    def test_combined_filters(self):
        filters = WorkflowFilter(
            search="Sales",
            status="active",
            trigger_type="schedule",
            min_version=1,
            max_version=5,
            limit=50,
        )

        assert filters.status == WorkflowStatus.ACTIVE
        assert filters.min_version == 1
        assert filters.max_version == 5
        assert filters.limit == 50

    @pytest.mark.parametrize(
        "minimum, maximum",
        [
            (1, 1),
            (1, 10),
            (None, 10),
            (1, None),
        ],
    )
    def test_valid_version_ranges(self, minimum, maximum):
        filters = WorkflowFilter(
            min_version=minimum,
            max_version=maximum,
        )

        assert filters.min_version == minimum
        assert filters.max_version == maximum

    @pytest.mark.parametrize(
        "field",
        [
            "name",
            "trigger_type",
            "status",
            "version",
            "last_executed_at",
            "created_at",
            "updated_at",
        ],
    )
    def test_allowed_sort_fields(self, field):
        filters = WorkflowFilter(sort_by=field)

        assert filters.sort_by == field

    @pytest.mark.parametrize(
        "data",
        [
            {"status": "unknown"},
            {"trigger_type": "unknown"},
            {"search": ""},
            {"search": "   "},
            {"min_version": 0},
            {"max_version": 0},
            {"min_version": 10, "max_version": 2},
            {"sort_by": "settings"},
            {"sort_by": "definition"},
            {"sort_by": "trigger_config"},
            {"sort_order": "invalid"},
            {"limit": 0},
            {"limit": 101},
            {"offset": -1},
        ],
    )
    def test_invalid_filters(self, data):
        with pytest.raises(ValidationError):
            WorkflowFilter(**data)


# ============================================================
# Pagination tests
# ============================================================


class TestWorkflowListResponse:

    def test_empty_response(self):
        response = WorkflowListResponse(
            items=[],
            pagination=PaginationMeta(
                total=0,
                limit=20,
                offset=0,
            ),
        )

        assert response.items == []
        assert response.pagination.total_pages == 0

    def test_populated_response(self, orm_workflow):
        workflow = WorkflowResponse.model_validate(
            orm_workflow
        )

        response = WorkflowListResponse(
            items=[workflow],
            pagination=PaginationMeta(
                total=1,
                limit=20,
                offset=0,
            ),
        )

        assert len(response.items) == 1
        assert response.items[0].id == orm_workflow.id
        assert "example-secret" not in response.model_dump_json()
