"""Shared repository query validation."""

import math
from datetime import datetime
from uuid import UUID

from app.schemas.limits import MAX_INTEGER


def validate_text(
    value,
    maximum,
    *,
    strip=True,
    allow_empty=False,
):
    """Validate database-safe query text."""

    if not isinstance(value, str):
        raise ValueError("Invalid text.")

    if strip:
        value = value.strip()

    minimum = 0 if allow_empty else 1

    if not minimum <= len(value) <= maximum:
        raise ValueError("Invalid text length.")

    if "\x00" in value:
        raise ValueError("Invalid text.")

    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("Invalid text.") from None

    return value


def validate_uuid(value):
    if not isinstance(value, UUID):
        raise ValueError("Invalid identifier.")

    return value


def validate_integer(value, minimum, maximum):
    if (
        type(value) is not int
        or not minimum <= value <= maximum
    ):
        raise ValueError("Invalid integer value.")

    return value


def validate_boolean(value):
    if type(value) is not bool:
        raise ValueError("Invalid boolean value.")

    return value


def validate_score(value):
    if (
        type(value) not in (int, float)
        or not 0 <= value <= 1
        or not math.isfinite(value)
    ):
        raise ValueError("Invalid score.")

    return float(value)


def validate_timestamp(value):
    if (
        not isinstance(value, datetime)
        or value.utcoffset() is None
    ):
        raise ValueError(
            "Timezone-aware timestamp required."
        )

    return value


def validate_range(lower, upper):
    if (
        lower is not None
        and upper is not None
        and lower > upper
    ):
        raise ValueError("Invalid filter range.")


def validate_choice(value, allowed):
    if (
        not isinstance(value, str)
        or value not in allowed
    ):
        raise ValueError("Unsupported query value.")

    return value


def validate_pagination(limit, offset):
    """Validate pagination with compatible error messages."""

    try:
        validate_integer(limit, 1, 100)
    except ValueError:
        raise ValueError(
            "limit must be an integer between 1 and 100."
        ) from None

    try:
        validate_integer(offset, 0, MAX_INTEGER)
    except ValueError:
        raise ValueError(
            "offset is outside the permitted range."
        ) from None


def validate_sort(sort_by, sort_order, allowed):
    """Validate sorting with compatible error messages."""

    try:
        validate_choice(sort_by, allowed)
    except ValueError:
        raise ValueError(
            "Unsupported sorting field."
        ) from None

    try:
        validate_choice(sort_order, ("asc", "desc"))
    except ValueError:
        raise ValueError(
            "sort_order must be asc or desc."
        ) from None
