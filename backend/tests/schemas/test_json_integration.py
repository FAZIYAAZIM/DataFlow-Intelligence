
import uuid

import pytest

from pydantic import ValidationError

from app.schemas import (
    AnomalyCreate,
    DataRecordCreate,
    DataSourceCreate,
    DataSourceUpdate,
    DatasetCreate,
    DatasetUpdate,
    PredictionComplete,
    PredictionCreate,
    PredictionEvaluation,
    PredictionRequest,
    WorkflowCreate,
    WorkflowDefinition,
    WorkflowEdge,
    WorkflowExecutionCreate,
    WorkflowExecutionRequest,
    WorkflowNode,
    WorkflowSnapshot,
    WorkflowUpdate,
)


# ============================================================
# Test constants
# ============================================================


DATASET_ID = uuid.uuid4()
DATA_SOURCE_ID = uuid.uuid4()
WORKFLOW_ID = uuid.uuid4()


INVALID_JSON_OBJECTS = [
    {"value": float("nan")},
    {"value": float("inf")},
    {"value": float("-inf")},
    {"nested": {"value": float("nan")}},
    {"nested": [1, float("inf")]},
    {"value": "invalid\x00string"},
    {"invalid\x00key": 100},
    {"value": "\ud800"},
    {"invalid\udfffkey": 100},
    {123: "invalid key"},
]


VALID_JSON_OBJECT = {
    "name": "DataFlow Intelligence",
    "active": True,
    "count": 100,
    "score": 0.95,
    "nested": {
        "values": [1, 2, None, "valid"],
    },
}


# ============================================================
# Schema field inventory
# ============================================================


JSON_FIELDS = [
    (
        DataSourceCreate,
        {
            "name": "Test Source",
            "source_type": "rest_api",
        },
        "configuration",
    ),
    (
        DataSourceUpdate,
        {},
        "configuration",
    ),
    (
        DatasetCreate,
        {
            "name": "Test Dataset",
            "data_source_id": DATA_SOURCE_ID,
        },
        "schema_definition",
    ),
    (
        DatasetCreate,
        {
            "name": "Test Dataset",
            "data_source_id": DATA_SOURCE_ID,
        },
        "metadata_info",
    ),
    (
        DatasetUpdate,
        {},
        "schema_definition",
    ),
    (
        DatasetUpdate,
        {},
        "metadata_info",
    ),
    (
        DataRecordCreate,
        {
            "dataset_id": DATASET_ID,
        },
        "payload",
    ),
    (
        AnomalyCreate,
        {
            "dataset_id": DATASET_ID,
            "anomaly_type": "statistical",
            "algorithm": "z_score",
            "anomaly_score": 0.95,
            "severity": "high",
            "title": "Test Anomaly",
        },
        "details",
    ),
    (
        WorkflowCreate,
        {
            "name": "Test Workflow",
        },
        "trigger_config",
    ),
    (
        WorkflowCreate,
        {
            "name": "Test Workflow",
        },
        "settings",
    ),
    (
        WorkflowUpdate,
        {},
        "trigger_config",
    ),
    (
        WorkflowUpdate,
        {},
        "settings",
    ),
    (
        WorkflowExecutionRequest,
        {},
        "input_data",
    ),
    (
        WorkflowSnapshot,
        {
            "definition": {
                "nodes": [],
                "edges": [],
            },
            "settings": {},
        },
        "trigger_config",
    ),
    (
        WorkflowSnapshot,
        {
            "definition": {
                "nodes": [],
                "edges": [],
            },
            "trigger_config": {},
        },
        "settings",
    ),
    (
        WorkflowExecutionCreate,
        {
            "workflow_id": WORKFLOW_ID,
            "workflow_version": 1,
            "workflow_snapshot": {
                "definition": {
                    "nodes": [],
                    "edges": [],
                },
                "trigger_config": {},
                "settings": {},
            },
            "trigger_type": "manual",
            "max_retries": 3,
            "timeout_seconds": 300,
        },
        "trigger_payload",
    ),
    (
        WorkflowExecutionCreate,
        {
            "workflow_id": WORKFLOW_ID,
            "workflow_version": 1,
            "workflow_snapshot": {
                "definition": {
                    "nodes": [],
                    "edges": [],
                },
                "trigger_config": {},
                "settings": {},
            },
            "trigger_type": "manual",
            "max_retries": 3,
            "timeout_seconds": 300,
        },
        "input_data",
    ),
    (
        PredictionRequest,
        {
            "dataset_id": DATASET_ID,
            "prediction_type": "forecasting",
            "target_field": "temperature",
        },
        "input_data",
    ),
    (
        PredictionCreate,
        {
            "dataset_id": DATASET_ID,
            "prediction_type": "forecasting",
            "target_field": "temperature",
            "model_name": "Test Model",
            "model_version": "1.0",
            "algorithm": "linear_regression",
        },
        "model_parameters",
    ),
    (
        PredictionCreate,
        {
            "dataset_id": DATASET_ID,
            "prediction_type": "forecasting",
            "target_field": "temperature",
            "model_name": "Test Model",
            "model_version": "1.0",
            "algorithm": "linear_regression",
        },
        "metadata_info",
    ),
    (
        PredictionComplete,
        {},
        "prediction_result",
    ),
    (
        PredictionComplete,
        {
            "prediction_result": {},
        },
        "metrics",
    ),
    (
        PredictionEvaluation,
        {},
        "actual_result",
    ),
    (
        PredictionEvaluation,
        {
            "actual_result": {},
        },
        "metrics",
    ),
]


# ============================================================
# Application JSON field validation
# ============================================================


class TestApplicationJsonFields:

    @pytest.mark.parametrize(
        "schema, base_data, field_name",
        JSON_FIELDS,
    )
    def test_valid_json_preserved(
        self,
        schema,
        base_data,
        field_name,
    ):

        data = {
            **base_data,
            field_name: VALID_JSON_OBJECT,
        }

        result = schema.model_validate(data)

        assert (
            getattr(result, field_name)
            == VALID_JSON_OBJECT
        )

    @pytest.mark.parametrize(
        "invalid_json",
        INVALID_JSON_OBJECTS,
    )
    @pytest.mark.parametrize(
        "schema, base_data, field_name",
        JSON_FIELDS,
    )
    def test_invalid_json_rejected(
        self,
        schema,
        base_data,
        field_name,
        invalid_json,
    ):

        # Confirm the remaining fields are valid.
        schema.model_validate({
            **base_data,
            field_name: VALID_JSON_OBJECT,
        })

        data = {
            **base_data,
            field_name: invalid_json,
        }

        with pytest.raises(ValidationError) as exc:

            schema.model_validate(data)

        assert any(
            error["loc"]
            and error["loc"][0] == field_name
            for error in exc.value.errors(
                include_input=False,
                include_context=False,
            )
        )


# ============================================================
# Workflow node extra-field validation
# ============================================================


class TestWorkflowNodeJson:

    def test_valid_extra_fields(self):

        node = WorkflowNode(
            id="node_1",
            type="action",
            configuration=VALID_JSON_OBJECT,
        )

        assert (
            node.model_extra["configuration"]
            == VALID_JSON_OBJECT
        )

    @pytest.mark.parametrize(
        "invalid_json",
        INVALID_JSON_OBJECTS,
    )
    def test_invalid_extra_values(
        self, invalid_json
    ):

        with pytest.raises(ValidationError):

            WorkflowNode(
                id="node_1",
                type="action",
                configuration=invalid_json,
            )

    @pytest.mark.parametrize(
        "invalid_key",
        [
            "invalid\x00key",
            "invalid\ud800key",
        ],
    )
    def test_invalid_extra_keys(
        self, invalid_key
    ):

        with pytest.raises(ValidationError):

            WorkflowNode.model_validate({
                "id": "node_1",
                "type": "action",
                invalid_key: 100,
            })


# ============================================================
# Workflow edge JSON validation
# ============================================================


class TestWorkflowEdgeJson:

    def test_valid_extra_fields(self):

        edge = WorkflowEdge(
            source="node_1",
            target="node_2",
            metadata=VALID_JSON_OBJECT,
        )

        assert (
            edge.model_extra["metadata"]
            == VALID_JSON_OBJECT
        )

    @pytest.mark.parametrize(
        "invalid_json",
        INVALID_JSON_OBJECTS,
    )
    def test_invalid_extra_values(
        self, invalid_json
    ):

        with pytest.raises(ValidationError):

            WorkflowEdge(
                source="node_1",
                target="node_2",
                metadata=invalid_json,
            )

    @pytest.mark.parametrize(
        "invalid_key",
        [
            "invalid\x00key",
            "invalid\ud800key",
        ],
    )
    def test_invalid_extra_keys(
        self, invalid_key
    ):

        with pytest.raises(ValidationError):

            WorkflowEdge.model_validate({
                "source": "node_1",
                "target": "node_2",
                invalid_key: 100,
            })

    @pytest.mark.parametrize(
        "condition",
        [
            None,
            True,
            False,
            100,
            "success",
            {"operator": "gte", "value": 0.75},
        ],
    )
    def test_valid_conditions(self, condition):

        edge = WorkflowEdge(
            source="node_1",
            target="node_2",
            condition=condition,
        )

        assert edge.condition == condition

    @pytest.mark.parametrize(
        "condition",
        [
            float("nan"),
            float("inf"),
            float("-inf"),
            "invalid\x00value",
            "\ud800",
            {"value": float("nan")},
            [1, float("inf")],
        ],
    )
    def test_invalid_conditions(self, condition):

        with pytest.raises(ValidationError):

            WorkflowEdge(
                source="node_1",
                target="node_2",
                condition=condition,
            )


# ============================================================
# Nested workflow definition validation
# ============================================================


class TestNestedWorkflowJson:

    def test_valid_nested_definition(self):

        definition = WorkflowDefinition(
            nodes=[
                {
                    "id": "node_1",
                    "type": "trigger",
                },
                {
                    "id": "node_2",
                    "type": "action",
                    "configuration": VALID_JSON_OBJECT,
                },
            ],
            edges=[
                {
                    "source": "node_1",
                    "target": "node_2",
                    "condition": True,
                },
            ],
        )

        assert len(definition.nodes) == 2
        assert len(definition.edges) == 1

    def test_invalid_nested_node(self):

        with pytest.raises(ValidationError):

            WorkflowDefinition(
                nodes=[
                    {
                        "id": "node_1",
                        "type": "action",
                        "configuration": {
                            "value": float("nan"),
                        },
                    },
                ],
            )

    def test_invalid_nested_edge(self):

        with pytest.raises(ValidationError):

            WorkflowDefinition(
                nodes=[
                    {
                        "id": "node_1",
                        "type": "trigger",
                    },
                    {
                        "id": "node_2",
                        "type": "action",
                    },
                ],
                edges=[
                    {
                        "source": "node_1",
                        "target": "node_2",
                        "condition": {
                            "value": float("inf"),
                        },
                    },
                ],
            )
