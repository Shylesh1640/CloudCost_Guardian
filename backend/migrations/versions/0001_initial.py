"""Initial schema: application features, system metrics, feature metrics.

Revision ID: 0001_initial
Revises:
Create Date: 2026-11-27
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "application_features",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("display_name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("flag_key", sa.String(length=100), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_application_features_id", "application_features", ["id"])
    op.create_index(
        "ix_application_features_name", "application_features", ["name"], unique=True
    )
    op.create_index(
        "ix_application_features_flag_key", "application_features", ["flag_key"]
    )

    op.create_table(
        "metric_snapshots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cpu_percent", sa.Float(), nullable=False),
        sa.Column("memory_percent", sa.Float(), nullable=False),
        sa.Column("memory_used_mb", sa.Float(), nullable=False),
        sa.Column("disk_percent", sa.Float(), nullable=False),
        sa.Column("disk_used_mb", sa.Float(), nullable=False),
        sa.Column("net_sent_mb", sa.Float(), nullable=False),
        sa.Column("net_recv_mb", sa.Float(), nullable=False),
        sa.Column("process_count", sa.Integer(), nullable=False),
        sa.Column(
            "collected_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_metric_snapshots_id", "metric_snapshots", ["id"])
    op.create_index(
        "ix_metric_snapshots_collected_at", "metric_snapshots", ["collected_at"]
    )

    op.create_table(
        "feature_metrics",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("feature_name", sa.String(length=100), nullable=False),
        sa.Column("request_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_rate", sa.Float(), nullable=False, server_default="0"),
        sa.Column("avg_latency_ms", sa.Float(), nullable=False, server_default="0"),
        sa.Column("cpu_percent", sa.Float(), nullable=False, server_default="0"),
        sa.Column("memory_mb", sa.Float(), nullable=False, server_default="0"),
        sa.Column("queue_depth", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("window_seconds", sa.Float(), nullable=False, server_default="0"),
        sa.Column(
            "collected_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_feature_metrics_id", "feature_metrics", ["id"])
    op.create_index("ix_feature_metrics_feature_name", "feature_metrics", ["feature_name"])
    op.create_index("ix_feature_metrics_collected_at", "feature_metrics", ["collected_at"])


def downgrade() -> None:
    op.drop_index("ix_feature_metrics_collected_at", table_name="feature_metrics")
    op.drop_index("ix_feature_metrics_feature_name", table_name="feature_metrics")
    op.drop_index("ix_feature_metrics_id", table_name="feature_metrics")
    op.drop_table("feature_metrics")

    op.drop_index("ix_metric_snapshots_collected_at", table_name="metric_snapshots")
    op.drop_index("ix_metric_snapshots_id", table_name="metric_snapshots")
    op.drop_table("metric_snapshots")

    op.drop_index("ix_application_features_flag_key", table_name="application_features")
    op.drop_index("ix_application_features_name", table_name="application_features")
    op.drop_index("ix_application_features_id", table_name="application_features")
    op.drop_table("application_features")
