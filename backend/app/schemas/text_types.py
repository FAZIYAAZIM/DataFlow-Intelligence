
"""
PostgreSQL-compatible text validation.
"""

from typing import Annotated

from pydantic import AfterValidator


def validate_database_text(value: str) -> str:
    """
    Reject text incompatible with UTF-8 PostgreSQL storage.
    """

    if "\x00" in value:
        raise ValueError(
            "Text cannot contain null characters."
        )

    try:
        value.encode("utf-8", errors="strict")

    except UnicodeEncodeError:
        raise ValueError(
            "Text must contain valid Unicode."
        ) from None

    return value


DatabaseText = Annotated[
    str,
    AfterValidator(validate_database_text),
]
