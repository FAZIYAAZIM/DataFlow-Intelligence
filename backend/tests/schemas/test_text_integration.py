
"""
Integration tests for database-compatible schema text.

Protects against Unicode, null-character, whitespace,
and validator-ordering regressions.
"""

import pytest

from pydantic import TypeAdapter, ValidationError

from app.schemas.user import FullName

from app.schemas.data_source import (
    DataSourceName,
    DataSourceDescription,
    DataSourceFilter,
)

from app.schemas.dataset import (
    DatasetName,
    DatasetDescription,
)

from app.schemas.data_record import (
    ExternalID,
    IdempotencyKey,
)

from app.schemas.anomaly import (
    AnomalyType,
    AlgorithmName,
    AnomalyTitle,
    AnomalyDescription,
)

from app.schemas.workflow import (
    WorkflowName,
    WorkflowDescription,
    NodeType,
    WorkflowNode,
)

from app.schemas.workflow_execution import (
    ExecutionIdempotencyKey,
)

from app.schemas.prediction import (
    PredictionTarget,
    PredictionModelName,
    PredictionModelVersion,
    PredictionAlgorithm,
    PredictionFailure,
)


TEXT_ALIASES = [
    FullName,
    DataSourceName,
    DataSourceDescription,
    DatasetName,
    DatasetDescription,
    ExternalID,
    IdempotencyKey,
    AnomalyType,
    AlgorithmName,
    AnomalyTitle,
    AnomalyDescription,
    WorkflowName,
    WorkflowDescription,
    NodeType,
    ExecutionIdempotencyKey,
    PredictionTarget,
    PredictionModelName,
    PredictionModelVersion,
    PredictionAlgorithm,
]


NONEMPTY_TRIMMED_ALIASES = [
    FullName,
    DataSourceName,
    DatasetName,
    AnomalyType,
    AlgorithmName,
    AnomalyTitle,
    WorkflowName,
    NodeType,
    ExecutionIdempotencyKey,
    PredictionTarget,
    PredictionModelName,
    PredictionModelVersion,
    PredictionAlgorithm,
]


DESCRIPTION_ALIASES = [
    DataSourceDescription,
    DatasetDescription,
    AnomalyDescription,
    WorkflowDescription,
]


IDENTIFIER_ALIASES = [
    ExternalID,
    IdempotencyKey,
]


INVALID_TEXT = [
    "\x00",
    "invalid\x00text",
    "\x00prefix",
    "suffix\x00",
    "\ud800",
    "\udfff",
    "invalid\ud800text",
]


class TestDatabaseTextAliases:

    @pytest.mark.parametrize("alias", TEXT_ALIASES)
    @pytest.mark.parametrize(
        "value",
        [
            "DataFlow",
            "বাংলা",
            "नमस्ते",
            "Analytics 🚀",
            "Café",
        ],
    )
    def test_valid_unicode(self, alias, value):

        adapter = TypeAdapter(alias)

        assert adapter.validate_python(value) == value

    @pytest.mark.parametrize("alias", TEXT_ALIASES)
    @pytest.mark.parametrize("value", INVALID_TEXT)
    def test_invalid_text(self, alias, value):

        adapter = TypeAdapter(alias)

        with pytest.raises(ValidationError):
            adapter.validate_python(value)


class TestWhitespaceRegression:

    @pytest.mark.parametrize(
        "alias",
        NONEMPTY_TRIMMED_ALIASES,
    )
    @pytest.mark.parametrize(
        "value",
        ["", " ", "   ", "\t", "\n", "\t\n"],
    )
    def test_blank_text_rejected(self, alias, value):

        adapter = TypeAdapter(alias)

        with pytest.raises(ValidationError):
            adapter.validate_python(value)

    @pytest.mark.parametrize(
        "alias",
        NONEMPTY_TRIMMED_ALIASES,
    )
    def test_whitespace_trimmed(self, alias):

        adapter = TypeAdapter(alias)

        assert adapter.validate_python(
            "  DataFlow  "
        ) == "DataFlow"

    @pytest.mark.parametrize(
        "alias",
        DESCRIPTION_ALIASES,
    )
    def test_description_can_be_empty(self, alias):

        adapter = TypeAdapter(alias)

        assert adapter.validate_python("   ") == ""

    @pytest.mark.parametrize(
        "alias",
        IDENTIFIER_ALIASES,
    )
    def test_identifier_whitespace_preserved(self, alias):

        adapter = TypeAdapter(alias)

        value = "  record-123  "

        assert adapter.validate_python(value) == value


class TestDataSourceSearch:

    @pytest.mark.parametrize(
        "value",
        INVALID_TEXT + ["", " ", "\t\n"],
    )
    def test_invalid_search(self, value):

        with pytest.raises(ValidationError) as exc:

            DataSourceFilter(search=value)

        assert any(
            error["loc"] == ("search",)
            for error in exc.value.errors()
        )

    def test_valid_search(self):

        result = DataSourceFilter(
            search="  Sales 🚀  "
        )

        assert result.search == "Sales 🚀"

    def test_optional_search(self):

        assert DataSourceFilter().search is None


class TestPredictionFailureText:

    @pytest.mark.parametrize(
        "value",
        INVALID_TEXT + ["", " ", "\t\n"],
    )
    def test_invalid_error_message(self, value):

        with pytest.raises(ValidationError) as exc:

            PredictionFailure(error_message=value)

        assert any(
            error["loc"] == ("error_message",)
            for error in exc.value.errors()
        )

    def test_valid_error_message(self):

        result = PredictionFailure(
            error_message="  Prediction failed  "
        )

        assert result.error_message == "Prediction failed"

    def test_error_message_hidden_from_repr(self):

        result = PredictionFailure(
            error_message="private-diagnostic-message"
        )

        assert "private-diagnostic-message" not in repr(
            result
        )


class TestWorkflowNodeText:

    @pytest.mark.parametrize("value", INVALID_TEXT)
    def test_invalid_node_type(self, value):

        with pytest.raises(ValidationError):

            WorkflowNode(
                id="node_1",
                type=value,
            )

    def test_valid_node_type(self):

        node = WorkflowNode(
            id="node_1",
            type="  condition  ",
        )

        assert node.type == "condition"


class TestJsonInput:

    @pytest.mark.parametrize("alias", TEXT_ALIASES)
    def test_json_null_character_rejected(self, alias):

        adapter = TypeAdapter(alias)

        with pytest.raises(ValidationError):

            adapter.validate_json(
                b'"invalid\\u0000text"'
            )

    @pytest.mark.parametrize("alias", TEXT_ALIASES)
    def test_json_unicode_round_trip(self, alias):

        adapter = TypeAdapter(alias)

        value = "DataFlow 🚀"

        validated = adapter.validate_python(value)

        serialized = adapter.dump_json(validated)

        assert adapter.validate_json(serialized) == value
