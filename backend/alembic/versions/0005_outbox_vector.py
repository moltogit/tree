"""transactional outbox and pgvector RAG documents

Revision ID: 0005_outbox_vector
Revises: 0004_media_sources
Create Date: 2026-12-15 00:00:04.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0005_outbox_vector"
down_revision: str | None = "0004_media_sources"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "outbox_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tree_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("trees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("type", sa.String(length=64), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "attempts",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("last_error", sa.Text(), nullable=True),
    )
    op.create_index(
        "ix_outbox_events_processed_at_occurred_at",
        "outbox_events",
        ["processed_at", "occurred_at"],
    )
    op.create_index("ix_outbox_events_tree_id", "outbox_events", ["tree_id"])

    op.create_table(
        "rag_documents",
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
            sa.ForeignKey("persons.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "doc_type",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'person_context'"),
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(384), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "tree_id",
            "person_id",
            "doc_type",
            name="uq_rag_documents_tree_person_doc_type",
        ),
    )
    op.create_index("ix_rag_documents_tree_id", "rag_documents", ["tree_id"])
    op.execute(
        "CREATE INDEX ix_rag_documents_embedding_hnsw "
        "ON rag_documents USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.drop_index(
        "ix_rag_documents_embedding_hnsw", table_name="rag_documents"
    )
    op.drop_index("ix_rag_documents_tree_id", table_name="rag_documents")
    op.drop_table("rag_documents")
    op.drop_index("ix_outbox_events_tree_id", table_name="outbox_events")
    op.drop_index(
        "ix_outbox_events_processed_at_occurred_at", table_name="outbox_events"
    )
    op.drop_table("outbox_events")
