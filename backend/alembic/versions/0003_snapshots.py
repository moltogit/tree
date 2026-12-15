"""snapshots

Revision ID: 0003_snapshots
Revises: 0002_share_links
Create Date: 2026-12-15 00:00:02.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_snapshots"
down_revision: str | None = "0002_share_links"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tree_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("trees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("label", sa.String(length=200), nullable=True),
        sa.Column("reason", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("person_count", sa.Integer(), nullable=False),
        sa.Column("union_count", sa.Integer(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    )
    op.create_index(
        "ix_snapshots_tree_id_created_at",
        "snapshots",
        ["tree_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_snapshots_tree_id_created_at", table_name="snapshots")
    op.drop_table("snapshots")
