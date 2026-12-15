"""core graph schema

Revision ID: 0001_core_graph
Revises:
Create Date: 2026-12-15 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_core_graph"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _date_columns(prefix: str) -> list[sa.Column]:
    return [
        sa.Column(f"{prefix}_raw", sa.String(length=120), nullable=True),
        sa.Column(f"{prefix}_qualifier", sa.String(length=16), nullable=True),
        sa.Column(f"{prefix}_precision", sa.String(length=16), nullable=True),
        sa.Column(f"{prefix}_year", sa.SmallInteger(), nullable=True),
        sa.Column(f"{prefix}_month", sa.SmallInteger(), nullable=True),
        sa.Column(f"{prefix}_day", sa.SmallInteger(), nullable=True),
        sa.Column(f"{prefix}_end_year", sa.SmallInteger(), nullable=True),
        sa.Column(f"{prefix}_end_month", sa.SmallInteger(), nullable=True),
        sa.Column(f"{prefix}_end_day", sa.SmallInteger(), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "trees",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "persons",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tree_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("trees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("gender", sa.String(length=16), nullable=False),
        *_date_columns("birth_date"),
        *_date_columns("death_date"),
        sa.Column("birth_place", sa.String(length=200), nullable=True),
        sa.Column("death_place", sa.String(length=200), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("position_x", sa.Double(), nullable=True),
        sa.Column("position_y", sa.Double(), nullable=True),
        sa.Column(
            "is_deleted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_persons_tree_id", "persons", ["tree_id"])
    op.create_index(
        "ix_persons_tree_id_is_deleted", "persons", ["tree_id", "is_deleted"]
    )

    op.create_table(
        "unions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tree_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("trees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_unions_tree_id", "unions", ["tree_id"])

    op.create_table(
        "union_partners",
        sa.Column(
            "union_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("unions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "person_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("persons.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "position",
            sa.SmallInteger(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )

    op.create_table(
        "union_children",
        sa.Column(
            "union_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("unions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "child_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("persons.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "position",
            sa.SmallInteger(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )

    op.create_table(
        "undo_entries",
        sa.Column("token", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tree_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("trees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_undo_entries_tree_id_created_at",
        "undo_entries",
        ["tree_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("undo_entries")
    op.drop_table("union_children")
    op.drop_table("union_partners")
    op.drop_table("unions")
    op.drop_table("persons")
    op.drop_table("trees")
