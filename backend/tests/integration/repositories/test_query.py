"""Shared query infrastructure tests."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.repositories.query import (
    validate_text,
    validate_uuid,
    validate_integer,
    validate_boolean,
    validate_score,
    validate_timestamp,
    validate_range,
    validate_choice,
    validate_pagination,
    validate_sort,
)

from app.repositories import (
    UserRepository,
    DataSourceRepository,
    DatasetRepository,
    DataRecordRepository,
    AnomalyRepository,
    WorkflowRepository,
    WorkflowExecutionRepository,
    PredictionRepository,
)


REPOSITORIES = (
    UserRepository,
    DataSourceRepository,
    DatasetRepository,
    DataRecordRepository,
    AnomalyRepository,
    WorkflowRepository,
    WorkflowExecutionRepository,
    PredictionRepository,
)


@pytest.mark.parametrize(
    "value",
    [None, 1, True, [], {}, b"text", "", "   ",
     "a\x00b", "\ud800", "a" * 151],
)
def test_invalid_text(value):
    with pytest.raises(ValueError):
        validate_text(value, 150)


@pytest.mark.parametrize(
    "value,expected",
    [
        ("hello", "hello"),
        (" hello ", "hello"),
        ("100%", "100%"),
        ("a_b", "a_b"),
        ("Unicode \u09ac", "Unicode \u09ac"),
    ],
)
def test_valid_text(value, expected):
    assert validate_text(value, 150) == expected


def test_preserve_whitespace():
    assert validate_text(
        " value ", 150, strip=False
    ) == " value "


def test_allow_empty():
    assert validate_text(
        " ", 150, allow_empty=True
    ) == ""


@pytest.mark.parametrize(
    "value",
    [None, "", 1, True, [], {}],
)
def test_invalid_uuid(value):
    with pytest.raises(ValueError):
        validate_uuid(value)


def test_valid_uuid():
    value = uuid4()
    assert validate_uuid(value) == value


@pytest.mark.parametrize(
    "value",
    [None, True, False, 1.0, "1", -1, 101, [], {}],
)
def test_invalid_integer(value):
    with pytest.raises(ValueError):
        validate_integer(value, 0, 100)


@pytest.mark.parametrize("value", [0, 1, 50, 100])
def test_valid_integer(value):
    assert validate_integer(value, 0, 100) == value


@pytest.mark.parametrize(
    "value",
    [None, 0, 1, "true", [], {}],
)
def test_invalid_boolean(value):
    with pytest.raises(ValueError):
        validate_boolean(value)


@pytest.mark.parametrize("value", [True, False])
def test_valid_boolean(value):
    assert validate_boolean(value) is value


@pytest.mark.parametrize(
    "value",
    [
        None, True, False, "0.5", -0.1, 1.1,
        float("nan"), float("inf"), float("-inf"),
        [], {},
    ],
)
def test_invalid_score(value):
    with pytest.raises(ValueError):
        validate_score(value)


@pytest.mark.parametrize("value", [0, 0.5, 1])
def test_valid_score(value):
    assert validate_score(value) == float(value)


@pytest.mark.parametrize(
    "value",
    [None, "2027-01-01", 123, datetime(2027, 1, 1)],
)
def test_invalid_timestamp(value):
    with pytest.raises(ValueError):
        validate_timestamp(value)


def test_valid_timestamp():
    value = datetime.now(timezone.utc)
    assert validate_timestamp(value) == value


@pytest.mark.parametrize(
    "lower,upper",
    [(None, None), (None, 10), (1, None),
     (1, 10), (10, 10)],
)
def test_valid_range(lower, upper):
    validate_range(lower, upper)


def test_reversed_range():
    with pytest.raises(ValueError):
        validate_range(10, 1)


@pytest.mark.parametrize(
    "value",
    [None, 1, True, [], {}, "unknown"],
)
def test_invalid_choice(value):
    with pytest.raises(ValueError):
        validate_choice(value, {"active", "paused"})


def test_valid_choice():
    assert validate_choice(
        "active", {"active", "paused"}
    ) == "active"


@pytest.mark.parametrize(
    "limit,offset",
    [
        (0, 0), (101, 0), (True, 0),
        (20, -1), (20, True),
        (20, 2147483648),
        ("20", 0), (20, "0"),
        ([], 0), (20, {}),
    ],
)
def test_invalid_pagination(limit, offset):
    with pytest.raises(ValueError):
        validate_pagination(limit, offset)


@pytest.mark.parametrize(
    "limit,offset",
    [(1, 0), (20, 0), (100, 2147483647)],
)
def test_valid_pagination(limit, offset):
    validate_pagination(limit, offset)


@pytest.mark.parametrize(
    "repository_class", REPOSITORIES
)
@pytest.mark.parametrize(
    "sort_by",
    [None, [], {}, 1, True, "unknown",
     "id DESC", "id; SELECT 1"],
)
def test_repository_invalid_sort(
    db_session, repository_class, sort_by
):
    repository = repository_class(db_session)

    with pytest.raises(ValueError):
        repository.find_many(sort_by=sort_by)


@pytest.mark.parametrize(
    "repository_class", REPOSITORIES
)
@pytest.mark.parametrize(
    "sort_order",
    [None, [], {}, 1, True, "ASC", "invalid"],
)
def test_repository_invalid_direction(
    db_session, repository_class, sort_order
):
    repository = repository_class(db_session)

    with pytest.raises(ValueError):
        repository.find_many(sort_order=sort_order)


@pytest.mark.parametrize(
    "repository_class", REPOSITORIES
)
@pytest.mark.parametrize(
    "limit,offset",
    [(0, 0), (101, 0), (True, 0), (20, -1),
     (20, True), (20, 2147483648)],
)
def test_repository_invalid_pagination(
    db_session, repository_class, limit, offset
):
    repository = repository_class(db_session)

    with pytest.raises(ValueError):
        repository.get_page(
            limit=limit,
            offset=offset,
        )


@pytest.mark.parametrize(
    "search",
    ["a\x00b", "\ud800"],
)
def test_user_invalid_database_text(
    db_session, search
):
    repository = UserRepository(db_session)

    with pytest.raises(ValueError):
        repository.list_users(search=search)


@pytest.mark.parametrize(
    "sort_order",
    [None, [], {}, True, "invalid"],
)
def test_anomaly_severity_invalid_direction(
    db_session, sort_order
):
    repository = AnomalyRepository(db_session)

    with pytest.raises(ValueError):
        repository.find_many(
            sort_by="severity",
            sort_order=sort_order,
        )
