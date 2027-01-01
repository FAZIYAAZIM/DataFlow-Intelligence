
"""Pagination boundary and input validation tests."""

import pytest

from pydantic import ValidationError

from app.schemas.common import (
    PaginationParams,
    PaginationMeta,
)

from app.schemas.limits import (
    MAX_INTEGER,
    MAX_BIGINT,
)


class TestPaginationBoundaries:

    @pytest.mark.parametrize(
        "offset",
        [0, 1, MAX_INTEGER - 1, MAX_INTEGER],
    )
    def test_valid_offset(self, offset):

        params = PaginationParams(offset=offset)

        assert params.offset == offset

    @pytest.mark.parametrize(
        "offset",
        [
            -1,
            MAX_INTEGER + 1,
            MAX_BIGINT,
            10**30,
        ],
    )
    def test_invalid_offset(self, offset):

        with pytest.raises(ValidationError):
            PaginationParams(offset=offset)

    @pytest.mark.parametrize(
        "total",
        [0, 1, MAX_BIGINT - 1, MAX_BIGINT],
    )
    def test_valid_total(self, total):

        metadata = PaginationMeta(
            total=total,
            limit=20,
            offset=0,
        )

        assert metadata.total == total

    @pytest.mark.parametrize(
        "total",
        [-1, MAX_BIGINT + 1, 10**30],
    )
    def test_invalid_total(self, total):

        with pytest.raises(ValidationError):

            PaginationMeta(
                total=total,
                limit=20,
                offset=0,
            )

    def test_metadata_offset_overflow(self):

        with pytest.raises(ValidationError):

            PaginationMeta(
                total=100,
                limit=20,
                offset=MAX_INTEGER + 1,
            )


class TestPaginationInputTypes:

    @pytest.mark.parametrize(
        "field",
        ["limit", "offset"],
    )
    @pytest.mark.parametrize(
        "value",
        [
            True,
            False,
            20.0,
            20.5,
            "20.0",
            "20.5",
            "abc",
            "",
            " ",
            " 20 ",
            "2e1",
            None,
            [],
            {},
        ],
    )
    def test_invalid_request_types(
        self,
        field,
        value,
    ):

        with pytest.raises(ValidationError):

            PaginationParams(
                **{field: value}
            )

    @pytest.mark.parametrize(
        "field",
        ["limit", "offset", "total"],
    )
    @pytest.mark.parametrize(
        "value",
        [
            True,
            False,
            20.0,
            20.5,
            "20.0",
            "abc",
            None,
        ],
    )
    def test_invalid_metadata_types(
        self,
        field,
        value,
    ):

        data = {
            "total": 100,
            "limit": 20,
            "offset": 0,
        }

        data[field] = value

        with pytest.raises(ValidationError):
            PaginationMeta(**data)

    @pytest.mark.parametrize(
        "limit, offset",
        [
            ("1", "0"),
            ("20", "100"),
            ("100", "1000"),
            ("20", str(MAX_INTEGER)),
        ],
    )
    def test_query_string_conversion(
        self,
        limit,
        offset,
    ):

        params = PaginationParams(
            limit=limit,
            offset=offset,
        )

        assert params.limit == int(limit)
        assert params.offset == int(offset)


class TestExtremePaginationMetadata:

    @pytest.mark.parametrize(
        "limit",
        [1, 20, 100],
    )
    def test_maximum_total_pages(self, limit):

        metadata = PaginationMeta(
            total=MAX_BIGINT,
            limit=limit,
            offset=0,
        )

        expected = (
            MAX_BIGINT + limit - 1
        ) // limit

        assert metadata.total_pages == expected

    def test_maximum_offset(self):

        metadata = PaginationMeta(
            total=MAX_BIGINT,
            limit=100,
            offset=MAX_INTEGER,
        )

        assert metadata.has_next is True
        assert metadata.has_previous is True

    def test_empty_dataset(self):

        metadata = PaginationMeta(
            total=0,
            limit=20,
            offset=MAX_INTEGER,
        )

        assert metadata.total_pages == 0
        assert metadata.has_next is False
        assert metadata.has_previous is False

    def test_offset_beyond_total(self):

        metadata = PaginationMeta(
            total=100,
            limit=20,
            offset=200,
        )

        assert metadata.total_pages == 5
        assert metadata.has_next is False
        assert metadata.has_previous is True

    def test_exact_last_page(self):

        metadata = PaginationMeta(
            total=100,
            limit=20,
            offset=80,
        )

        assert metadata.has_next is False
        assert metadata.has_previous is True

    def test_partial_last_page(self):

        metadata = PaginationMeta(
            total=101,
            limit=20,
            offset=100,
        )

        assert metadata.total_pages == 6
        assert metadata.has_next is False
        assert metadata.has_previous is True
