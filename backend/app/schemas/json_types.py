
import math

from typing import Annotated

from pydantic import (
    AfterValidator,
    BeforeValidator,
    JsonValue,
    Strict,
)


# ============================================================
# PostgreSQL JSONB compatibility validation
# ============================================================


def validate_json_string(value: str) -> str:
    """
    Reject strings incompatible with PostgreSQL JSONB
    and UTF-8 encoding.
    """

    if "\x00" in value:
        raise ValueError(
            "JSON strings cannot contain null characters."
        )

    try:
        value.encode("utf-8", errors="strict")

    except UnicodeEncodeError:
        raise ValueError(
            "JSON strings must contain valid Unicode."
        ) from None

    return value


def validate_json_value(value: JsonValue) -> JsonValue:
    """
    Recursively validate JSON values for PostgreSQL
    compatibility.

    Preserve valid JSON values without transformation.
    """

    if isinstance(value, str):
        validate_json_string(value)

    elif isinstance(value, float):

        if not math.isfinite(value):
            raise ValueError(
                "JSON numbers must be finite."
            )

    elif isinstance(value, dict):

        for key, item in value.items():
            validate_json_string(key)
            validate_json_value(item)

    elif isinstance(value, list):

        for item in value:
            validate_json_value(item)

    return value


def require_json_object(value):
    """
    Prevent coercion of non-object values.
    """

    if not isinstance(value, dict):
        raise ValueError(
            "A JSON object is required."
        )

    return value


def require_json_array(value):
    """
    Prevent coercion of non-array values.
    """

    if not isinstance(value, list):
        raise ValueError(
            "A JSON array is required."
        )

    return value


# ============================================================
# Reusable JSON types
# ============================================================


SafeJsonKey = Annotated[
    str,
    Strict(),
    AfterValidator(validate_json_string),
]


SafeJsonValue = Annotated[
    JsonValue,
    AfterValidator(validate_json_value),
]


SafeJsonObject = Annotated[
    dict[SafeJsonKey, SafeJsonValue],
    BeforeValidator(require_json_object),
]


SafeJsonArray = Annotated[
    list[SafeJsonValue],
    BeforeValidator(require_json_array),
]
