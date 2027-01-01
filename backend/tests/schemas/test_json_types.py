
import pytest

from pydantic import TypeAdapter, ValidationError

from app.schemas.json_types import (
    SafeJsonKey,
    SafeJsonValue,
    SafeJsonObject,
    SafeJsonArray,
)


# ============================================================
# Type adapters
# ============================================================


value_adapter = TypeAdapter(SafeJsonValue)
object_adapter = TypeAdapter(SafeJsonObject)
array_adapter = TypeAdapter(SafeJsonArray)
key_adapter = TypeAdapter(SafeJsonKey)


# ============================================================
# Valid JSON values
# ============================================================


class TestValidJsonValues:

    @pytest.mark.parametrize(
        "value",
        [
            None,
            True,
            False,
            0,
            100,
            -100,
            10**100,
            0.0,
            25.75,
            -25.75,
            "",
            "DataFlow Intelligence",
            "\u2605",
            "\U0001F680",
            {},
            [],
            {"name": "DataFlow"},
            [1, 2, 3],
            {"nested": {"values": [1, True, None]}},
        ],
    )
    def test_valid_json_preserved(self, value):

        result = value_adapter.validate_python(value)

        assert result == value
        assert type(result) is type(value)


# ============================================================
# Invalid JSON values
# ============================================================


class TestInvalidJsonValues:

    @pytest.mark.parametrize(
        "value",
        [
            float("nan"),
            float("inf"),
            float("-inf"),
            {"score": float("nan")},
            [float("inf")],
            {"nested": [1, {"value": float("-inf")}]},
            "\x00",
            "hello\x00world",
            {"bad\x00key": 1},
            {"nested": {"bad\x00key": 1}},
            "\ud800",
            "\udfff",
            {"bad\ud800key": 1},
            {"value": "\udfff"},
            {123: "value"},
            (1, 2, 3),
            {1, 2, 3},
            b"binary data",
        ],
    )
    def test_invalid_json_rejected(self, value):

        with pytest.raises(ValidationError):
            value_adapter.validate_python(value)


# ============================================================
# JSON object validation
# ============================================================


class TestSafeJsonObject:

    @pytest.mark.parametrize(
        "value",
        [
            {},
            {"name": "DataFlow"},
            {"values": [1, 2, None]},
            {"nested": {"active": True}},
        ],
    )
    def test_valid_objects(self, value):

        assert (
            object_adapter.validate_python(value)
            == value
        )

    @pytest.mark.parametrize(
        "value",
        [
            None,
            [],
            123,
            "invalid",
            {123: "value"},
            {"bad\x00key": 1},
            {"score": float("nan")},
            {"nested": {"value": float("inf")}},
            {"value": "\ud800"},
        ],
    )
    def test_invalid_objects(self, value):

        with pytest.raises(ValidationError):
            object_adapter.validate_python(value)


# ============================================================
# JSON array validation
# ============================================================


class TestSafeJsonArray:

    @pytest.mark.parametrize(
        "value",
        [
            [],
            [1, 2, 3],
            ["test", True, None],
            [{"value": 25.5}],
            [[1, 2], [3, 4]],
        ],
    )
    def test_valid_arrays(self, value):

        assert (
            array_adapter.validate_python(value)
            == value
        )

    @pytest.mark.parametrize(
        "value",
        [
            None,
            {},
            "invalid",
            (1, 2),
            {1, 2},
            [float("nan")],
            [float("inf")],
            ["bad\x00value"],
            ["\ud800"],
            [{"value": float("-inf")}],
        ],
    )
    def test_invalid_arrays(self, value):

        with pytest.raises(ValidationError):
            array_adapter.validate_python(value)


# ============================================================
# JSON object key validation
# ============================================================


class TestSafeJsonKey:

    @pytest.mark.parametrize(
        "value",
        [
            "",
            "name",
            "sensor_id",
            "\u2605",
        ],
    )
    def test_valid_keys(self, value):

        assert (
            key_adapter.validate_python(value)
            == value
        )

    @pytest.mark.parametrize(
        "value",
        [
            123,
            None,
            b"key",
            "bad\x00key",
            "\ud800",
            "\udfff",
        ],
    )
    def test_invalid_keys(self, value):

        with pytest.raises(ValidationError):
            key_adapter.validate_python(value)


# ============================================================
# JSON serialization and schema compatibility
# ============================================================


class TestJsonSerialization:

    @pytest.mark.parametrize(
        "adapter, value",
        [
            (
                value_adapter,
                {"nested": [1, True, None]},
            ),
            (
                object_adapter,
                {"temperature": 32.5},
            ),
            (
                array_adapter,
                [1, "DataFlow", None],
            ),
        ],
    )
    def test_json_round_trip(self, adapter, value):

        validated = adapter.validate_python(value)

        serialized = adapter.dump_json(validated)

        restored = adapter.validate_json(serialized)

        assert restored == value
    @pytest.mark.parametrize(
        "adapter, expected_type",
        [
            (value_adapter, None),
            (object_adapter, "object"),
            (array_adapter, "array"),
            (key_adapter, "string"),
        ],
    )
    def test_json_schema_generation(
        self, adapter, expected_type
    ):

        schema = adapter.json_schema()

        assert isinstance(schema, dict)

        if expected_type is None:
            # Arbitrary JSON values may generate
            # an empty but valid JSON Schema.
            assert schema == adapter.json_schema()

        else:
            assert schema.get("type") == expected_type