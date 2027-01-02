"""Single-statement pagination consistency tests."""

from uuid import uuid4

import pytest
from sqlalchemy import event

from app.models.user import User
from app.repositories import UserRepository


@pytest.fixture
def sample_users(db_session):
    repository = UserRepository(db_session)

    marker = uuid4().hex

    users = []

    for index in range(5):
        users.append(
            repository.create({
                "full_name": f"Pagination {index}",
                "email": f"{marker}-{index}@example.com",
                "hashed_password": "test-only-hash",
                "is_active": index % 2 == 0,
            })
        )

    return repository, users


def test_single_statement(db_session, sample_users):
    repository, users = sample_users

    connection = db_session.connection()
    statements = []

    def capture(
        conn, cursor, statement,
        parameters, context, executemany
    ):
        statements.append(statement)

    event.listen(
        connection,
        "before_cursor_execute",
        capture,
    )

    try:
        page = repository.get_page(
            User.id.in_([user.id for user in users]),
            limit=2,
            offset=0,
        )
    finally:
        event.remove(
            connection,
            "before_cursor_execute",
            capture,
        )

    assert len(statements) == 1
    assert page.total == 5
    assert len(page.items) == 2


@pytest.mark.parametrize(
    "offset,expected_count",
    [(0, 2), (2, 2), (4, 1), (5, 0), (100, 0)],
)
def test_page_boundaries(
    sample_users, offset, expected_count
):
    repository, users = sample_users

    page = repository.get_page(
        User.id.in_([user.id for user in users]),
        limit=2,
        offset=offset,
    )

    assert page.total == 5
    assert len(page.items) == expected_count
    assert page.offset == offset
    assert page.limit == 2


def test_empty_filtered_result(sample_users):
    repository, _ = sample_users

    page = repository.get_page(
        User.id == uuid4(),
        limit=20,
    )

    assert page.total == 0
    assert page.items == []
    assert page.total_pages == 0
    assert not page.has_next


@pytest.mark.parametrize(
    "sort_order", ["asc", "desc"]
)
def test_order_preserved(sample_users, sort_order):
    repository, users = sample_users

    condition = User.id.in_(
        [user.id for user in users]
    )

    expected = repository.find_many(
        condition,
        sort_by="full_name",
        sort_order=sort_order,
        limit=5,
    )

    page = repository.get_page(
        condition,
        sort_by="full_name",
        sort_order=sort_order,
        limit=5,
    )

    assert [item.id for item in page.items] == [
        item.id for item in expected
    ]


def test_combined_filters(sample_users):
    repository, users = sample_users

    page = repository.get_page(
        User.id.in_([user.id for user in users]),
        User.is_active.is_(True),
        limit=2,
    )

    assert page.total == 3
    assert len(page.items) == 2
    assert all(user.is_active for user in page.items)
    assert page.has_next


def test_no_overlap_between_pages(sample_users):
    repository, users = sample_users

    condition = User.id.in_(
        [user.id for user in users]
    )

    first = repository.get_page(
        condition,
        limit=2,
        offset=0,
    )

    second = repository.get_page(
        condition,
        limit=2,
        offset=2,
    )

    assert first.total == second.total == 5

    assert not (
        {item.id for item in first.items}
        & {item.id for item in second.items}
    )
