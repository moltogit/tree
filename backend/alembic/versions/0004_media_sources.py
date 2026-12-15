"""media and source citations

Revision ID: 0004_media_sources
Revises: 0003_snapshots
Create Date: 2026-12-15 00:00:03.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_media_sources"
down_revision: str | None = "0003_snapshots"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "media_objects",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tree_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("trees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "person_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("persons.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("filename", sa.String(length=300), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_media_objects_tree_id_person_id_role_status",
        "media_objects",
        ["tree_id", "person_id", "role", "status"],
    )
    op.create_index(
        "ix_media_objects_storage_key",
        "media_objects",
        ["storage_key"],
        unique=True,
    )

    op.create_table(
        "source_citations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tree_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("trees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "person_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("persons.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "media_object_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("media_objects.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("citation_text", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_source_citations_tree_id", "source_citations", ["tree_id"]
    )
    op.create_index(
        "ix_source_citations_person_id", "source_citations", ["person_id"]
    )


def downgrade() -> None:
    op.drop_index(
        "ix_source_citations_person_id", table_name="source_citations"
    )
    op.drop_index("ix_source_citations_tree_id", table_name="source_citations")
    op.drop_table("source_citations")
    op.drop_index("ix_media_objects_storage_key", table_name="media_objects")
    op.drop_index(
        "ix_media_objects_tree_id_person_id_role_status",
        table_name="media_objects",
    )
    op.drop_table("media_objects")
