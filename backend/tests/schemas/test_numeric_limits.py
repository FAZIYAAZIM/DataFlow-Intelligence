
"""
Regression tests for PostgreSQL numeric boundary alignment.
"""

from datetime import datetime, timezone
from typing import Annotated
from uuid import uuid4

import pytest
from pydantic import TypeAdapter, ValidationError

from app.schemas import (
    DatasetResponse,
    DatasetFilter,
    WorkflowResponse,
    WorkflowFilter,
    PredictionResponse,
    PredictionDetailResponse,
    PredictionFilter,
    PredictionComplete,
    PredictionFailure,
)

from app.schemas.limits import (
    MIN_INTEGER,
    MAX_INTEGER,
    MIN_BIGINT,
    MAX_BIGINT,
)


# ============================================================
# Numeric field inventory
# ============================================================

NUMERIC_FIELDS = [
    (DatasetResponse, "record_count", 0, MAX_BIGINT),
    (DatasetFilter, "min_record_count", 0, MAX_BIGINT),
    (DatasetFilter, "max_record_count", 0, MAX_BIGINT),

    (WorkflowResponse, "version", 1, MAX_INTEGER),
    (WorkflowFilter, "min_version", 1, MAX_INTEGER),
    (WorkflowFilter, "max_version", 1, MAX_INTEGER),

    (PredictionResponse, "duration_ms", 0, MAX_BIGINT),
    (PredictionDetailResponse, "duration_ms", 0, MAX_BIGINT),
    (PredictionFilter, "min_duration_ms", 0, MAX_BIGINT),
    (PredictionFilter, "max_duration_ms", 0, MAX_BIGINT),
    (PredictionComplete, "duration_ms", 0, MAX_BIGINT),
    (PredictionFailure, "duration_ms", 0, MAX_BIGINT),
]


def field_adapter(schema, field_name):
    """Reconstruct a field's annotated validation type."""

    field = schema.model_fields[field_name]

    annotation = Annotated[
        field.annotation,
        *field.metadata,
    ]

    return TypeAdapter(annotation)


# ============================================================
# Shared constants
# ============================================================

class TestPostgreSQLConstants:

    def test_integer_minimum(self):
        assert MIN_INTEGER == -(2 ** 31)

    def test_integer_maximum(self):
        assert MAX_INTEGER == (2 ** 31) - 1

    def test_bigint_minimum(self):
        assert MIN_BIGINT == -(2 ** 63)

    def test_bigint_maximum(self):
        assert MAX_BIGINT == (2 ** 63) - 1


# ============================================================
# Field-level numeric validation
# ============================================================

class TestNumericFieldBoundaries:

    @pytest.mark.parametrize(
        "schema,field_name,minimum,maximum",
        NUMERIC_FIELDS,
    )
    def test_minimum_accepted(
        self, schema, field_name, minimum, maximum
    ):
        adapter = field_adapter(schema, field_name)

        assert adapter.validate_python(minimum) == minimum

    @pytest.mark.parametrize(
        "schema,field_name,minimum,maximum",
        NUMERIC_FIELDS,
    )
    def test_maximum_accepted(
        self, schema, field_name, minimum, maximum
    ):
        adapter = field_adapter(schema, field_name)

        assert adapter.validate_python(maximum) == maximum

    @pytest.mark.parametrize(
        "schema,field_name,minimum,maximum",
        NUMERIC_FIELDS,
    )
    def test_below_minimum_rejected(
        self, schema, field_name, minimum, maximum
    ):
        adapter = field_adapter(schema, field_name)

        with pytest.raises(ValidationError):
            adapter.validate_python(minimum - 1)

    @pytest.mark.parametrize(
        "schema,field_name,minimum,maximum",
        NUMERIC_FIELDS,
    )
    def test_above_maximum_rejected(
        self, schema, field_name, minimum, maximum
    ):
        adapter = field_adapter(schema, field_name)

        with pytest.raises(ValidationError):
            adapter.validate_python(maximum + 1)

    @pytest.mark.parametrize(
        "schema,field_name,minimum,maximum",
        NUMERIC_FIELDS,
    )
    def test_extremely_large_integer_rejected(
        self, schema, field_name, minimum, maximum
    ):
        adapter = field_adapter(schema, field_name)

        with pytest.raises(ValidationError):
            adapter.validate_python(10 ** 100)

    @pytest.mark.parametrize(
        "schema,field_name,minimum,maximum",
        NUMERIC_FIELDS,
    )
    def test_upper_bound_metadata(
        self, schema, field_name, minimum, maximum
    ):
        field = schema.model_fields[field_name]

        upper_bounds = [
            item.le
            for item in field.metadata
            if hasattr(item, "le")
        ]

        assert maximum in upper_bounds


# ============================================================
# Complete filter validation
# ============================================================

class TestNumericFilterBoundaries:

    @pytest.mark.parametrize(
        "schema,min_field,max_field,maximum",
        [
            (
                DatasetFilter,
                "min_record_count",
                "max_record_count",
                MAX_BIGINT,
            ),
            (
                WorkflowFilter,
                "min_version",
                "max_version",
                MAX_INTEGER,
            ),
            (
                PredictionFilter,
                "min_duration_ms",
                "max_duration_ms",
                MAX_BIGINT,
            ),
        ],
    )
    def test_maximum_range_accepted(
        self, schema, min_field, max_field, maximum
    ):
        result = schema.model_validate({
            min_field: maximum,
            max_field: maximum,
        })

        assert getattr(result, min_field) == maximum
        assert getattr(result, max_field) == maximum

    @pytest.mark.parametrize(
        "schema,field_name,maximum",
        [
            (DatasetFilter, "min_record_count", MAX_BIGINT),
            (DatasetFilter, "max_record_count", MAX_BIGINT),
            (WorkflowFilter, "min_version", MAX_INTEGER),
            (WorkflowFilter, "max_version", MAX_INTEGER),
            (PredictionFilter, "min_duration_ms", MAX_BIGINT),
            (PredictionFilter, "max_duration_ms", MAX_BIGINT),
        ],
    )
    def test_filter_overflow_rejected(
        self, schema, field_name, maximum
    ):
        with pytest.raises(ValidationError) as exc:

            schema.model_validate({
                field_name: maximum + 1,
            })

        assert any(
            error["loc"] == (field_name,)
            for error in exc.value.errors()
        )


# ============================================================
# Prediction operation validation
# ============================================================

class TestPredictionDurationBoundaries:

    def test_completion_maximum_duration(self):

        result = PredictionComplete(
            prediction_result={"value": 100},
            duration_ms=MAX_BIGINT,
        )

        assert result.duration_ms == MAX_BIGINT

    def test_completion_duration_overflow(self):

        with pytest.raises(ValidationError):

            PredictionComplete(
                prediction_result={"value": 100},
                duration_ms=MAX_BIGINT + 1,
            )

    def test_failure_maximum_duration(self):

        result = PredictionFailure(
            error_message="Prediction failed",
            duration_ms=MAX_BIGINT,
        )

        assert result.duration_ms == MAX_BIGINT

    def test_failure_duration_overflow(self):

        with pytest.raises(ValidationError):

            PredictionFailure(
                error_message="Prediction failed",
                duration_ms=MAX_BIGINT + 1,
            )


# ============================================================
# Complete response validation
# ============================================================

class TestDatasetResponseBoundary:

    @staticmethod
    def response_data(record_count):

        now = datetime.now(timezone.utc)

        return {
            "id": uuid4(),
            "data_source_id": uuid4(),
            "name": "Test dataset",
            "description": None,
            "schema_definition": {},
            "metadata_info": {},
            "record_count": record_count,
            "is_active": True,
            "last_ingested_at": None,
            "created_at": now,
            "updated_at": now,
        }

    def test_maximum_record_count(self):

        result = DatasetResponse.model_validate(
            self.response_data(MAX_BIGINT)
        )

        assert result.record_count == MAX_BIGINT

    def test_record_count_overflow(self):

        with pytest.raises(ValidationError):

            DatasetResponse.model_validate(
                self.response_data(MAX_BIGINT + 1)
            )
