"""Add feature flag change audit table.

Revision ID: 0002_feature_flag_changes
Revises: 0001_initial
Create Date: 2026-11-27
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_feature_flag_changes"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "feature_flag_changes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("flag_name", sa.String(length=255), nullable=False),
        sa.Column("previous_enabled", sa.Boolean(), nullable=True),
        sa.Column("new_enabled", sa.Boolean(), nullable=True),
        sa.Column("previous_value", sa.JSON(), nullable=True),
        sa.Column("new_value", sa.JSON(), nullable=True),
        sa.Column("change_source", sa.String(length=50), nullable=False),
        sa.Column("changed_by", sa.String(length=255), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_feature_flag_changes_id", "feature_flag_changes", ["id"]
    )
    op.create_index(
        "ix_feature_flag_changes_flag_name",
        "feature_flag_changes",
        ["flag_name"],
    )
    op.create_index(
        "ix_feature_flag_changes_created_at",
        "feature_flag_changes",
        ["created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_feature_flag_changes_created_at", table_name="feature_flag_changes"
    )
    op.drop_index(
        "ix_feature_flag_changes_flag_name", table_name="feature_flag_changes"
    )
    op.drop_index(
        "ix_feature_flag_changes_id", table_name="feature_flag_changes"
    )
    op.drop_table("feature_flag_changes")
