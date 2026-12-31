
"""create anomalies table with dataset record integrity

Revision ID: 706dcc34afff
Revises: 9419a45cf907
Create Date: 2026-12-31 17:31:17.975389

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# Revision identifiers, used by Alembic.
revision: str = "706dcc34afff"

down_revision: Union[str, Sequence[str], None] = "9419a45cf907"

branch_labels: Union[str, Sequence[str], None] = None

depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""

    # Create the referenced unique constraint first.
    op.create_unique_constraint(
        "uq_data_records_dataset_id",
        "data_records",
        ["dataset_id", "id"],
    )

    # Create the anomalies table.
    op.create_table(
        "anomalies",

        sa.Column(
            "id",
            sa.Uuid(),
            nullable=False,
        ),

        sa.Column(
            "dataset_id",
            sa.Uuid(),
            nullable=False,
        ),

        sa.Column(
            "data_record_id",
            sa.Uuid(),
            nullable=True,
        ),

        sa.Column(
            "anomaly_type",
            sa.String(length=50),
            nullable=False,
        ),

        sa.Column(
            "algorithm",
            sa.String(length=100),
            nullable=False,
        ),

        sa.Column(
            "anomaly_score",
            sa.Float(),
            nullable=False,
        ),

        sa.Column(
            "severity",
            sa.String(length=20),
            nullable=False,
        ),

        sa.Column(
            "title",
            sa.String(length=200),
            nullable=False,
        ),

        sa.Column(
            "description",
            sa.Text(),
            nullable=True,
        ),

        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),

        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'open'"),
            nullable=False,
        ),

        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),

        sa.Column(
            "acknowledged_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),

        sa.Column(
            "resolved_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),

        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),

        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),

        sa.CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')",
            name="ck_anomalies_severity",
        ),

        sa.CheckConstraint(
            "status IN ('open', 'acknowledged', 'resolved', 'dismissed')",
            name="ck_anomalies_status",
        ),

        sa.CheckConstraint(
            "anomaly_score >= 0 AND anomaly_score <= 1",
            name="ck_anomalies_score_range",
        ),

        sa.ForeignKeyConstraint(
            ["dataset_id", "data_record_id"],
            ["data_records.dataset_id", "data_records.id"],
            name="fk_anomalies_dataset_record",
            ondelete="SET NULL (data_record_id)",
        ),

        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            ondelete="CASCADE",
        ),

        sa.PrimaryKeyConstraint("id"),
    )

    # Create anomaly indexes.
    op.create_index(
        op.f("ix_anomalies_data_record_id"),
        "anomalies",
        ["data_record_id"],
        unique=False,
    )

    op.create_index(
        "ix_anomalies_dataset_detected_at",
        "anomalies",
        ["dataset_id", "detected_at"],
        unique=False,
    )

    op.create_index(
        "ix_anomalies_dataset_severity",
        "anomalies",
        ["dataset_id", "severity"],
        unique=False,
    )

    op.create_index(
        "ix_anomalies_dataset_status",
        "anomalies",
        ["dataset_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""

    # Remove anomaly indexes.
    op.drop_index(
        "ix_anomalies_dataset_status",
        table_name="anomalies",
    )

    op.drop_index(
        "ix_anomalies_dataset_severity",
        table_name="anomalies",
    )

    op.drop_index(
        "ix_anomalies_dataset_detected_at",
        table_name="anomalies",
    )

    op.drop_index(
        op.f("ix_anomalies_data_record_id"),
        table_name="anomalies",
    )

    # Remove the dependent table first.
    op.drop_table("anomalies")

    # Remove the referenced unique constraint last.
    op.drop_constraint(
        "uq_data_records_dataset_id",
        "data_records",
        type_="unique",
    )
