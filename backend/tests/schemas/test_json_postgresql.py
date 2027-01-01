
import json
import os

import pytest

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.session import engine

from app.schemas.json_types import (
    SafeJsonValue,
    SafeJsonObject,
    SafeJsonArray,
)


# ============================================================
# Database integration test configuration
# ============================================================


pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="PostgreSQL integration tests are disabled.",
)


value_adapter = TypeAdapter(SafeJsonValue)
object_adapter = TypeAdapter(SafeJsonObject)
array_adapter = TypeAdapter(SafeJsonArray)


# ============================================================
# PostgreSQL JSONB round-trip helper
# ============================================================


def postgres_json_round_trip(value):
    """
    Serialize a Python JSON value, convert it to
    PostgreSQL JSONB, and retrieve the decoded value.

    No permanent database records are created.
    """

    serialized = json.dumps(
        value,
        ensure_ascii=True,
        allow_nan=False,
    )

    with engine.connect() as connection:

        result = connection.execute(
            text(
                "SELECT CAST(:payload AS JSONB)"
            ),
            {
                "payload": serialized,
            },
        ).scalar_one()

    return result


# ============================================================
# Valid JSON value compatibility
# ============================================================


class TestPostgreSQLJsonValues:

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
            -(10**100),
            0.0,
            25.75,
            -25.75,
            "",
            "DataFlow Intelligence",
            "\u2605",
            "\U0001F680",
            "\u0928\u092e\u0938\u094d\u0924\u0947",
            "\u09ac\u09be\u0982\u09b2\u09be",
            {},
            [],
            [1, 2, 3],
            {"name": "DataFlow"},
            {
                "nested": {
                    "values": [1, True, None],
                },
            },
        ],
    )
    def test_valid_json_round_trip(self, value):

        validated = value_adapter.validate_python(
            value
        )

        restored = postgres_json_round_trip(
            validated
        )

        assert restored == value


# ============================================================
# JSON object compatibility
# ============================================================


class TestPostgreSQLJsonObjects:

    @pytest.mark.parametrize(
        "value",
        [
            {},
            {"temperature": 32.5},
            {"active": True},
            {"value": None},
            {"": "empty key"},
            {"\u2605": "Unicode key"},
            {
                "sensor": {
                    "id": "SENSOR_001",
                    "readings": [20.5, 21.7, 23.2],
                },
            },
            {
                "metadata": {
                    "version": 1,
                    "enabled": True,
                    "tags": ["analytics", "stream"],
                },
            },
        ],
    )
    def test_object_round_trip(self, value):

        validated = object_adapter.validate_python(
            value
        )

        restored = postgres_json_round_trip(
            validated
        )

        assert restored == value
        assert isinstance(restored, dict)


# ============================================================
# JSON array compatibility
# ============================================================


class TestPostgreSQLJsonArrays:

    @pytest.mark.parametrize(
        "value",
        [
            [],
            [1, 2, 3],
            [True, False, None],
            ["DataFlow", "\u2605"],
            [[1, 2], [3, 4]],
            [
                {"sensor": "A", "value": 25.5},
                {"sensor": "B", "value": 27.2},
            ],
        ],
    )
    def test_array_round_trip(self, value):

        validated = array_adapter.validate_python(
            value
        )

        restored = postgres_json_round_trip(
            validated
        )

        assert restored == value
        assert isinstance(restored, list)


# ============================================================
# Invalid JSON rejected before database communication
# ============================================================


class TestPreDatabaseJsonValidation:

    @pytest.mark.parametrize(
        "value",
        [
            float("nan"),
            float("inf"),
            float("-inf"),
            {"value": float("nan")},
            {"values": [float("inf")]},
            "\x00",
            {"bad\x00key": 100},
            "\ud800",
            {"value": "\udfff"},
            {123: "invalid key"},
            (1, 2, 3),
            {1, 2, 3},
        ],
    )
    def test_invalid_value_rejected(self, value):

        with pytest.raises(ValidationError):

            value_adapter.validate_python(value)


# ============================================================
# PostgreSQL's own JSONB restrictions
# ============================================================


class TestPostgreSQLJsonRestrictions:

    @pytest.mark.parametrize(
        "raw_json",
        [
            '{"value": NaN}',
            '{"value": Infinity}',
            '{"value": -Infinity}',
            r'{"value": "\u0000"}',
            r'{"bad\u0000key": 100}',
            r'{"value": "\ud800"}',
            r'{"value": "\udfff"}',
        ],
    )
    def test_database_rejects_invalid_jsonb(
        self,
        raw_json,
    ):

        with engine.connect() as connection:

            with pytest.raises(DBAPIError) as exc:

                connection.execute(
                    text(
                        "SELECT CAST(:payload AS JSONB)"
                    ),
                    {
                        "payload": raw_json,
                    },
                )

            sqlstate = getattr(
                exc.value.orig,
                "sqlstate",
                None,
            )

            # SQLSTATE class 22 represents data exceptions.
            assert sqlstate is not None
            assert sqlstate.startswith("22")

            connection.rollback()
