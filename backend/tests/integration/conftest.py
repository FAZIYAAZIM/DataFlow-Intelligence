import os

import pytest
from sqlalchemy.orm import Session

from app.db.session import engine


@pytest.fixture
def db_session():
    """
    Provide an isolated database session for each test.
    """

    if os.getenv("RUN_DB_TESTS") != "1":
        pytest.skip("Database integration tests are disabled.")

    if (
        engine.url.host not in ("localhost", "127.0.0.1")
        or engine.url.database != "dataflow_intelligence"
    ):
        pytest.fail("Tests require the local development database.")

    connection = engine.connect()
    transaction = connection.begin()

    session = Session(
        bind=connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )

    try:
        yield session

    finally:
        session.close()

        if transaction.is_active:
            transaction.rollback()

        connection.close()