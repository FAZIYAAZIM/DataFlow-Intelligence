
"""
Unit tests for PostgreSQL-compatible text validation.
"""

import pytest

from pydantic import TypeAdapter, ValidationError

from app.schemas.text_types import (
    DatabaseText,
    validate_database_text,
)


adapter = TypeAdapter(DatabaseText)


class TestValidDatabaseText:

    @pytest.mark.parametrize(
        "value",
        [
            "",
            "DataFlow Intelligence",
            "Sales Dataset",
            "123456789",
            "   ",
            "  preserve whitespace  ",
            "line one\nline two",
            "column one\tcolumn two",
            "Hindi: नमस्ते",
            "Bengali: বাংলা",
            "Arabic: مرحبا",
            "Chinese: 数据",
            "Japanese: データ",
            "Analytics 🚀",
            "Temperature: 25°C",
            "Café",
            "e\u0301",
            "Special characters: @#$%&*",
        ],
    )
    def test_valid_text_accepted(self, value):

        result = adapter.validate_python(value)

        assert result == value


class TestInvalidDatabaseText:

    @pytest.mark.parametrize(
        "value",
        [
            "\x00",
            "hello\x00world",
            "\x00prefix",
            "suffix\x00",
            "multiple\x00null\x00characters",
            "\ud800",
            "\udfff",
            "invalid\ud800text",
            "\udc00",
            "\ud800\udc00",
        ],
    )
    def test_invalid_text_rejected(self, value):

        with pytest.raises(ValidationError):
            adapter.validate_python(value)


class TestDirectValidation:

    def test_valid_text_preserved(self):

        value = "  DataFlow 🚀  "

        assert validate_database_text(value) == value

    def test_null_character_rejected(self):

        with pytest.raises(
            ValueError,
            match="null characters",
        ):
            validate_database_text("test\x00value")

    def test_invalid_unicode_rejected(self):

        with pytest.raises(
            ValueError,
            match="valid Unicode",
        ):
            validate_database_text("\ud800")


class TestTextSerialization:

    @pytest.mark.parametrize(
        "value",
        [
            "DataFlow Intelligence",
            "বাংলা",
            "Analytics 🚀",
            "  preserve whitespace  ",
            "line one\nline two",
        ],
    )
    def test_json_round_trip(self, value):

        validated = adapter.validate_python(value)

        serialized = adapter.dump_json(validated)

        restored = adapter.validate_json(serialized)

        assert restored == value


class TestJsonSchema:

    def test_schema_is_string(self):

        schema = adapter.json_schema()

        assert schema["type"] == "string"
