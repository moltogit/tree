"""share links

Revision ID: 0002_share_links
Revises: 0001_core_graph
Create Date: 2026-12-15 00:00:01.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_share_links"
down_revision: str | None = "0001_core_graph"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "share_links",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tree_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("trees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token", sa.String(length=128), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column(
            "redact_living",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_share_links_tree_id", "share_links", ["tree_id"])
    op.create_index(
        "ix_share_links_token", "share_links", ["token"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_share_links_token", table_name="share_links")
    op.drop_index("ix_share_links_tree_id", table_name="share_links")
    op.drop_table("share_links")
