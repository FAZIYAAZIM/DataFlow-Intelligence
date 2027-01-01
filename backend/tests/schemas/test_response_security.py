
"""Permanent response serialization security tests."""

import uuid

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.schemas import (
    UserResponse,
    DataSourceResponse,
    WorkflowResponse,
    WorkflowExecutionResponse,
    PredictionResponse,
    PredictionDetailResponse,
)

from app.schemas.common import (
    PaginationMeta,
    PaginatedResponse,
)


SECRET = "dataflow-test-secret-123456"

NOW = datetime.now(timezone.utc)


# ============================================================
# Sensitive field policies
# ============================================================


RESPONSE_POLICIES = {
    UserResponse: {
        "password",
        "hashed_password",
        "refresh_token",
        "access_token",
    },
    DataSourceResponse: {
        "configuration",
        "credentials",
        "api_key",
        "password",
        "secret_key",
    },
    WorkflowResponse: {
        "definition",
        "trigger_config",
        "settings",
    },
    WorkflowExecutionResponse: {
        "workflow_snapshot",
        "trigger_payload",
        "idempotency_key",
        "input_data",
        "output_data",
        "step_results",
        "error_message",
        "error_details",
    },
    PredictionResponse: {
        "input_data",
        "prediction_result",
        "actual_result",
        "metrics",
        "model_parameters",
        "metadata_info",
        "error_message",
    },
}


RESPONSE_SCHEMAS = list(RESPONSE_POLICIES)


POLICY_CASES = [
    (schema, field)
    for schema, fields in RESPONSE_POLICIES.items()
    for field in sorted(fields)
]


# ============================================================
# Response fixtures
# ============================================================


def make_response_data(schema):

    timestamps = {
        "created_at": NOW,
        "updated_at": NOW,
    }

    if schema is UserResponse:

        return {
            "id": uuid.uuid4(),
            "full_name": "DataFlow User",
            "email": "user@example.com",
            "is_active": True,
            "is_superuser": False,
            **timestamps,
        }

    if schema is DataSourceResponse:

        return {
            "id": uuid.uuid4(),
            "user_id": uuid.uuid4(),
            "name": "Example Data Source",
            "description": None,
            "source_type": "rest_api",
            "is_active": True,
            **timestamps,
        }

    if schema is WorkflowResponse:

        return {
            "id": uuid.uuid4(),
            "user_id": uuid.uuid4(),
            "name": "Example Workflow",
            "description": None,
            "trigger_type": "manual",
            "status": "draft",
            "version": 1,
            "max_retries": 3,
            "timeout_seconds": 300,
            "last_executed_at": None,
            **timestamps,
        }

    if schema is WorkflowExecutionResponse:

        return {
            "id": uuid.uuid4(),
            "workflow_id": uuid.uuid4(),
            "workflow_version": 1,
            "trigger_type": "manual",
            "status": "pending",
            "attempt": 1,
            "max_retries": 3,
            "timeout_seconds": 300,
            "duration_ms": None,
            "next_retry_at": None,
            "started_at": None,
            "finished_at": None,
            "cancelled_at": None,
            **timestamps,
        }

    if schema is PredictionResponse:

        return {
            "id": uuid.uuid4(),
            "dataset_id": uuid.uuid4(),
            "prediction_type": "regression",
            "target_field": "temperature",
            "model_name": "Example Model",
            "model_version": "1.0",
            "algorithm": "linear_regression",
            "status": "pending",
            "confidence_score": None,
            "duration_ms": None,
            "prediction_timestamp": None,
            "generated_at": None,
            "evaluated_at": None,
            **timestamps,
        }

    raise ValueError(
        f"Unsupported response schema: {schema.__name__}"
    )


# ============================================================
# Field declaration security
# ============================================================


class TestResponseFieldPolicies:

    @pytest.mark.parametrize(
        "schema, field",
        POLICY_CASES,
    )
    def test_sensitive_field_not_declared(
        self,
        schema,
        field,
    ):

        assert field not in schema.model_fields

    @pytest.mark.parametrize(
        "schema, field",
        POLICY_CASES,
    )
    def test_sensitive_field_not_in_json_schema(
        self,
        schema,
        field,
    ):

        properties = schema.model_json_schema(
            mode="serialization"
        ).get("properties", {})

        assert field not in properties


# ============================================================
# Actual serialization security
# ============================================================


class TestSensitiveSerialization:

    @pytest.mark.parametrize(
        "schema, field",
        POLICY_CASES,
    )
    def test_dictionary_input_excludes_secret(
        self,
        schema,
        field,
    ):

        data = make_response_data(schema)

        data[field] = SECRET

        response = schema.model_validate(data)

        assert field not in response.model_dump()
        assert SECRET not in response.model_dump_json()

    @pytest.mark.parametrize(
        "schema, field",
        POLICY_CASES,
    )
    def test_attribute_input_excludes_secret(
        self,
        schema,
        field,
    ):

        data = make_response_data(schema)

        data[field] = SECRET

        obj = SimpleNamespace(**data)

        response = schema.model_validate(obj)

        assert field not in response.model_dump()
        assert SECRET not in response.model_dump_json()

    @pytest.mark.parametrize(
        "schema",
        RESPONSE_SCHEMAS,
    )
    def test_multiple_sensitive_fields_excluded(
        self,
        schema,
    ):

        data = make_response_data(schema)

        for field in RESPONSE_POLICIES[schema]:
            data[field] = SECRET

        response = schema.model_validate(data)

        serialized = response.model_dump()

        assert not (
            set(serialized)
            & RESPONSE_POLICIES[schema]
        )

        assert SECRET not in response.model_dump_json()

    @pytest.mark.parametrize(
        "schema",
        RESPONSE_SCHEMAS,
    )
    def test_unknown_attribute_excluded(
        self,
        schema,
    ):

        data = make_response_data(schema)

        data["internal_secret"] = SECRET

        response = schema.model_validate(
            SimpleNamespace(**data)
        )

        assert "internal_secret" not in response.model_dump()

        assert SECRET not in response.model_dump_json()


# ============================================================
# Nested pagination serialization
# ============================================================


class TestNestedResponseSecurity:

    @pytest.mark.parametrize(
        "schema",
        RESPONSE_SCHEMAS,
    )
    def test_paginated_response_excludes_secrets(
        self,
        schema,
    ):

        data = make_response_data(schema)

        for field in RESPONSE_POLICIES[schema]:
            data[field] = SECRET

        response = PaginatedResponse[schema](
            items=[data],
            pagination=PaginationMeta(
                total=1,
                limit=20,
                offset=0,
            ),
        )

        serialized = response.model_dump()

        item = serialized["items"][0]

        assert not (
            set(item)
            & RESPONSE_POLICIES[schema]
        )

        assert SECRET not in response.model_dump_json()

    def test_prediction_detail_serialized_as_summary(self):

        data = make_response_data(PredictionResponse)

        detail = PredictionDetailResponse(
            **data,
            input_data={"secret": SECRET},
            prediction_result=None,
            actual_result=None,
            metrics={},
            model_parameters={},
            metadata_info={},
            error_message=None,
        )

        response = PaginatedResponse[PredictionResponse](
            items=[detail],
            pagination=PaginationMeta(
                total=1,
                limit=20,
                offset=0,
            ),
        )

        item = response.model_dump()["items"][0]

        assert "input_data" not in item
        assert "model_parameters" not in item
        assert SECRET not in response.model_dump_json()


# ============================================================
# Serialization configuration
# ============================================================


class TestResponseConfiguration:

    @pytest.mark.parametrize(
        "schema",
        RESPONSE_SCHEMAS,
    )
    def test_from_attributes_enabled(self, schema):

        assert (
            schema.model_config.get("from_attributes")
            is True
        )

    @pytest.mark.parametrize(
        "schema",
        RESPONSE_SCHEMAS,
    )
    def test_validation_inputs_hidden(self, schema):

        assert (
            schema.model_config.get("hide_input_in_errors")
            is True
        )
