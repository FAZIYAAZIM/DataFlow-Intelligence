
"""Sorting allowlist and inherited pagination tests."""

from typing import get_args

import pytest

from pydantic import ValidationError

from app.schemas import (
    DataSourceFilter,
    DatasetFilter,
    DataRecordFilter,
    AnomalyFilter,
    WorkflowFilter,
    WorkflowExecutionFilter,
    PredictionFilter,
)

from app.schemas.limits import MAX_INTEGER


FILTER_SCHEMAS = [
    DataSourceFilter,
    DatasetFilter,
    DataRecordFilter,
    AnomalyFilter,
    WorkflowFilter,
    WorkflowExecutionFilter,
    PredictionFilter,
]


EXPECTED_SORT_FIELDS = {
    DataSourceFilter: {
        "name",
        "source_type",
        "is_active",
        "created_at",
        "updated_at",
    },
    DatasetFilter: {
        "name",
        "record_count",
        "is_active",
        "last_ingested_at",
        "created_at",
        "updated_at",
    },
    DataRecordFilter: {
        "external_id",
        "validation_status",
        "event_timestamp",
        "ingested_at",
        "created_at",
    },
    AnomalyFilter: {
        "anomaly_score",
        "severity",
        "status",
        "detected_at",
        "created_at",
        "updated_at",
    },
    WorkflowFilter: {
        "name",
        "trigger_type",
        "status",
        "version",
        "last_executed_at",
        "created_at",
        "updated_at",
    },
    WorkflowExecutionFilter: {
        "workflow_version",
        "status",
        "attempt",
        "duration_ms",
        "started_at",
        "finished_at",
        "next_retry_at",
        "created_at",
        "updated_at",
    },
    PredictionFilter: {
        "prediction_type",
        "target_field",
        "model_name",
        "status",
        "confidence_score",
        "duration_ms",
        "prediction_timestamp",
        "generated_at",
        "evaluated_at",
        "created_at",
        "updated_at",
    },
}


INVALID_SORT_FIELDS = [
    "",
    " ",
    "unknown_field",
    "hashed_password",
    "password",
    "configuration",
    "secret_key",
    "created_at desc",
    "created_at, updated_at",
    "users.email",
    "CREATED_AT",
    " created_at ",
    None,
    123,
]


VALID_SORT_CASES = [
    (schema, field)
    for schema, fields in EXPECTED_SORT_FIELDS.items()
    for field in sorted(fields)
]


class TestSortingAllowlist:

    @pytest.mark.parametrize("schema", FILTER_SCHEMAS)
    def test_exact_allowlist(self, schema):

        actual = set(
            get_args(
                schema.model_fields["sort_by"].annotation
            )
        )

        assert actual == EXPECTED_SORT_FIELDS[schema]

    @pytest.mark.parametrize(
        "schema, field",
        VALID_SORT_CASES,
    )
    def test_valid_sort_field(self, schema, field):

        filters = schema(sort_by=field)

        assert filters.sort_by == field

    @pytest.mark.parametrize("schema", FILTER_SCHEMAS)
    @pytest.mark.parametrize("field", INVALID_SORT_FIELDS)
    def test_invalid_sort_field(self, schema, field):

        with pytest.raises(ValidationError):
            schema(sort_by=field)

    @pytest.mark.parametrize("schema", FILTER_SCHEMAS)
    def test_default_sort_field(self, schema):

        filters = schema()

        assert (
            filters.sort_by
            in EXPECTED_SORT_FIELDS[schema]
        )


class TestSortingDirection:

    @pytest.mark.parametrize("schema", FILTER_SCHEMAS)
    @pytest.mark.parametrize("order", ["asc", "desc"])
    def test_valid_sort_order(self, schema, order):

        filters = schema(sort_order=order)

        assert filters.sort_order.value == order

    @pytest.mark.parametrize("schema", FILTER_SCHEMAS)
    @pytest.mark.parametrize(
        "order",
        [
            "",
            "ASC",
            "DESC",
            "ascending",
            "descending",
            "invalid",
            " desc ",
            None,
        ],
    )
    def test_invalid_sort_order(self, schema, order):

        with pytest.raises(ValidationError):
            schema(sort_order=order)


class TestInheritedPagination:

    @pytest.mark.parametrize("schema", FILTER_SCHEMAS)
    def test_default_pagination(self, schema):

        filters = schema()

        assert filters.limit == 20
        assert filters.offset == 0

    @pytest.mark.parametrize("schema", FILTER_SCHEMAS)
    def test_query_string_pagination(self, schema):

        filters = schema(
            limit="50",
            offset="100",
        )

        assert filters.limit == 50
        assert filters.offset == 100

    @pytest.mark.parametrize("schema", FILTER_SCHEMAS)
    def test_maximum_offset(self, schema):

        filters = schema(offset=MAX_INTEGER)

        assert filters.offset == MAX_INTEGER

    @pytest.mark.parametrize("schema", FILTER_SCHEMAS)
    @pytest.mark.parametrize(
        "invalid_data",
        [
            {"limit": 0},
            {"limit": 101},
            {"limit": True},
            {"limit": 20.0},
            {"offset": -1},
            {"offset": MAX_INTEGER + 1},
            {"offset": False},
            {"offset": 20.0},
            {"offset": "20.5"},
            {"offset": "abc"},
        ],
    )
    def test_invalid_pagination(
        self,
        schema,
        invalid_data,
    ):

        with pytest.raises(ValidationError):
            schema(**invalid_data)

    @pytest.mark.parametrize("schema", FILTER_SCHEMAS)
    def test_unknown_parameter_rejected(self, schema):

        with pytest.raises(ValidationError):
            schema(unknown_parameter="invalid")
