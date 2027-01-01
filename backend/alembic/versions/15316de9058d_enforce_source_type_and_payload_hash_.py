
"""Enforce source type and payload hash constraints.

Revision ID: 15316de9058d
Revises: 4b834cb0203a
Create Date: 2027-01-01 04:17:21.716261
"""

from typing import Sequence, Union

from alembic import op


# Revision identifiers used by Alembic.

revision: str = "15316de9058d"

down_revision: Union[str, Sequence[str], None] = "4b834cb0203a"

branch_labels: Union[str, Sequence[str], None] = None

depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Apply database integrity constraints."""

    op.create_check_constraint(
        "ck_data_sources_source_type",
        "data_sources",
        "source_type IN ("
        "'rest_api', 'database', 'csv', 'json', "
        "'webhook', 'stream', 'manual'"
        ")",
    )

    op.create_check_constraint(
        "ck_data_records_payload_hash",
        "data_records",
        "payload_hash IS NULL OR "
        "payload_hash ~ '^[a-f0-9]{64}$'",
    )


def downgrade() -> None:
    """Remove database integrity constraints."""

    op.drop_constraint(
        "ck_data_records_payload_hash",
        "data_records",
        type_="check",
    )

    op.drop_constraint(
        "ck_data_sources_source_type",
        "data_sources",
        type_="check",
    )
