
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from pydantic import Field, ValidationError

from app.schemas.common import (
    BaseSchema,
    MessageResponse,
    NonEmptyString,
    PaginatedResponse,
    PaginationMeta,
    PaginationParams,
    RequestSchema,
    ResponseSchema,
    SortOrder,
    SortParams,
    TimestampSchema,
)


# ============================================================
# Base schema tests
# ============================================================


class TestBaseSchema:

    def test_valid_default(self):

        class ExampleSchema(BaseSchema):
            count: int = Field(default=5, ge=0)

        assert ExampleSchema().count == 5

    def test_invalid_default_rejected(self):

        class ExampleSchema(BaseSchema):
            count: int = Field(default=-1, ge=0)

        with pytest.raises(ValidationError):
            ExampleSchema()


# ============================================================
# Request schema tests
# ============================================================


class TestRequestSchema:

    def test_valid_request(self):

        class ExampleRequest(RequestSchema):
            name: str

        request = ExampleRequest(name="DataFlow")

        assert request.name == "DataFlow"

    def test_extra_field_rejected(self):

        class ExampleRequest(RequestSchema):
            name: str

        with pytest.raises(ValidationError):
            ExampleRequest(
                name="DataFlow",
                unauthorized=True,
            )

    def test_missing_required_field_rejected(self):

        class ExampleRequest(RequestSchema):
            name: str

        with pytest.raises(ValidationError):
            ExampleRequest()


# ============================================================
# Response schema tests
# ============================================================


class TestResponseSchema:

    def test_dictionary_serialization(self):

        class ExampleResponse(ResponseSchema):
            name: str

        response = ExampleResponse.model_validate(
            {"name": "DataFlow"}
        )

        assert response.name == "DataFlow"

    def test_attribute_serialization(self):

        class ExampleResponse(ResponseSchema):
            name: str

        obj = SimpleNamespace(name="DataFlow")

        response = ExampleResponse.model_validate(obj)

        assert response.name == "DataFlow"

    def test_undeclared_attribute_excluded(self):

        class ExampleResponse(ResponseSchema):
            name: str

        obj = SimpleNamespace(
            name="DataFlow",
            secret="example-secret",
        )

        response = ExampleResponse.model_validate(obj)

        assert "secret" not in response.model_dump()

        assert "example-secret" not in (
            response.model_dump_json()
        )


# ============================================================
# Timestamp schema tests
# ============================================================


class TestTimestampSchema:

    def test_timezone_aware_timestamps(self):

        now = datetime.now(timezone.utc)

        schema = TimestampSchema(
            created_at=now,
            updated_at=now,
        )

        assert schema.created_at == now
        assert schema.updated_at == now

    @pytest.mark.parametrize(
        "field",
        ["created_at", "updated_at"],
    )
    def test_naive_timestamp_rejected(self, field):

        now = datetime.now(timezone.utc)

        data = {
            "created_at": now,
            "updated_at": now,
        }

        data[field] = datetime(2027, 1, 1)

        with pytest.raises(ValidationError):
            TimestampSchema(**data)

    def test_missing_timestamps_rejected(self):

        with pytest.raises(ValidationError):
            TimestampSchema()


# ============================================================
# Non-empty string tests
# ============================================================


class TestNonEmptyString:

    @pytest.mark.parametrize(
        "value, expected",
        [
            ("DataFlow", "DataFlow"),
            ("  DataFlow  ", "DataFlow"),
            ("\tDataFlow\n", "DataFlow"),
        ],
    )
    def test_valid_strings(self, value, expected):

        class ExampleSchema(BaseSchema):
            name: NonEmptyString

        schema = ExampleSchema(name=value)

        assert schema.name == expected

    @pytest.mark.parametrize(
        "value",
        ["", " ", "   ", "\t", "\n", None],
    )
    def test_invalid_strings(self, value):

        class ExampleSchema(BaseSchema):
            name: NonEmptyString

        with pytest.raises(ValidationError):
            ExampleSchema(name=value)


# ============================================================
# Pagination parameter tests
# ============================================================


class TestPaginationParams:

    def test_default_pagination(self):

        params = PaginationParams()

        assert params.limit == 20
        assert params.offset == 0

    @pytest.mark.parametrize(
        "limit",
        [1, 20, 50, 100],
    )
    def test_valid_limits(self, limit):

        params = PaginationParams(limit=limit)

        assert params.limit == limit

    @pytest.mark.parametrize(
        "limit",
        [-10, -1, 0, 101, 1000],
    )
    def test_invalid_limits(self, limit):

        with pytest.raises(ValidationError):
            PaginationParams(limit=limit)

    @pytest.mark.parametrize(
        "offset",
        [0, 1, 20, 100, 10000],
    )
    def test_valid_offsets(self, offset):

        params = PaginationParams(offset=offset)

        assert params.offset == offset

    @pytest.mark.parametrize(
        "offset",
        [-1, -10, -100],
    )
    def test_invalid_offsets(self, offset):

        with pytest.raises(ValidationError):
            PaginationParams(offset=offset)

    def test_extra_parameter_rejected(self):

        with pytest.raises(ValidationError):
            PaginationParams(page_size=50)


# ============================================================
# Pagination metadata tests
# ============================================================


class TestPaginationMeta:

    @pytest.mark.parametrize(
        "total, limit, expected_pages",
        [
            (0, 20, 0),
            (1, 20, 1),
            (20, 20, 1),
            (21, 20, 2),
            (100, 20, 5),
            (101, 20, 6),
            (1000, 100, 10),
        ],
    )
    def test_total_pages(
        self,
        total,
        limit,
        expected_pages,
    ):

        metadata = PaginationMeta(
            total=total,
            limit=limit,
            offset=0,
        )

        assert metadata.total_pages == expected_pages

    @pytest.mark.parametrize(
        "total, limit, offset, expected",
        [
            (0, 20, 0, False),
            (20, 20, 0, False),
            (21, 20, 0, True),
            (100, 20, 20, True),
            (100, 20, 80, False),
            (100, 20, 100, False),
        ],
    )
    def test_has_next(
        self,
        total,
        limit,
        offset,
        expected,
    ):

        metadata = PaginationMeta(
            total=total,
            limit=limit,
            offset=offset,
        )

        assert metadata.has_next is expected

    @pytest.mark.parametrize(
        "total, offset, expected",
        [
            (0, 0, False),
            (0, 20, False),
            (100, 0, False),
            (100, 20, True),
            (100, 80, True),
        ],
    )
    def test_has_previous(
        self,
        total,
        offset,
        expected,
    ):

        metadata = PaginationMeta(
            total=total,
            limit=20,
            offset=offset,
        )

        assert metadata.has_previous is expected

    @pytest.mark.parametrize(
        "invalid_data",
        [
            {"total": -1},
            {"limit": 0},
            {"limit": 101},
            {"offset": -1},
        ],
    )
    def test_invalid_metadata(self, invalid_data):

        data = {
            "total": 100,
            "limit": 20,
            "offset": 0,
        }

        data.update(invalid_data)

        with pytest.raises(ValidationError):
            PaginationMeta(**data)

    def test_computed_fields_serialized(self):

        metadata = PaginationMeta(
            total=45,
            limit=20,
            offset=20,
        )

        data = metadata.model_dump()

        assert data["total_pages"] == 3
        assert data["has_next"] is True
        assert data["has_previous"] is True


# ============================================================
# Generic paginated response tests
# ============================================================


class TestPaginatedResponse:

    def test_empty_response(self):

        response = PaginatedResponse[int](
            items=[],
            pagination=PaginationMeta(
                total=0,
                limit=20,
                offset=0,
            ),
        )

        assert response.items == []
        assert response.pagination.total_pages == 0

    def test_integer_items(self):

        response = PaginatedResponse[int](
            items=[1, 2, 3],
            pagination=PaginationMeta(
                total=3,
                limit=20,
                offset=0,
            ),
        )

        assert response.items == [1, 2, 3]

    def test_nested_schema_items(self):

        response = PaginatedResponse[MessageResponse](
            items=[
                {"message": "First"},
                {"message": "Second"},
            ],
            pagination=PaginationMeta(
                total=2,
                limit=20,
                offset=0,
            ),
        )

        assert len(response.items) == 2

        assert isinstance(
            response.items[0],
            MessageResponse,
        )

        assert response.items[0].message == "First"

    def test_invalid_item_type_rejected(self):

        with pytest.raises(ValidationError):

            PaginatedResponse[int](
                items=["invalid"],
                pagination=PaginationMeta(
                    total=1,
                    limit=20,
                    offset=0,
                ),
            )


# ============================================================
# Sorting tests
# ============================================================


class TestSortParams:

    def test_default_sorting(self):

        params = SortParams()

        assert params.sort_by == "created_at"
        assert params.sort_order == SortOrder.DESC

    @pytest.mark.parametrize(
        "order",
        ["asc", "desc"],
    )
    def test_valid_sort_orders(self, order):

        params = SortParams(sort_order=order)

        assert params.sort_order.value == order

    @pytest.mark.parametrize(
        "order",
        ["ascending", "descending", "", "invalid"],
    )
    def test_invalid_sort_orders(self, order):

        with pytest.raises(ValidationError):
            SortParams(sort_order=order)

    def test_sort_field_whitespace_removed(self):

        params = SortParams(sort_by="  name  ")

        assert params.sort_by == "name"

    @pytest.mark.parametrize(
        "field",
        ["", "   ", "A" * 101],
    )
    def test_invalid_sort_fields(self, field):

        with pytest.raises(ValidationError):
            SortParams(sort_by=field)


# ============================================================
# Message response tests
# ============================================================


class TestMessageResponse:

    def test_valid_message(self):

        response = MessageResponse(
            message="Operation successful"
        )

        assert response.message == "Operation successful"

    def test_message_whitespace_removed(self):

        response = MessageResponse(
            message="  Success  "
        )

        assert response.message == "Success"

    @pytest.mark.parametrize(
        "message",
        ["", " ", "\t", None],
    )
    def test_invalid_messages(self, message):

        with pytest.raises(ValidationError):
            MessageResponse(message=message)

    def test_message_serialization(self):

        response = MessageResponse(message="Success")

        assert response.model_dump() == {
            "message": "Success"
        }
