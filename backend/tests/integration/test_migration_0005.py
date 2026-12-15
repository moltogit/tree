"""Integration tests for migration 0005 (outbox + pgvector)."""

from __future__ import annotations

import asyncio

from alembic import command
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integration.helpers import alembic_config, table_names


async def _inspect(
    database_url: str,
) -> tuple[set[str], str, set[str], dict[str, str], dict[str, str]]:
    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as connection:
            indexes = await connection.execute(
                text(
                    "SELECT indexname, indexdef FROM pg_indexes "
                    "WHERE schemaname = 'public' "
                    "AND tablename IN ('outbox_events', 'rag_documents')"
                )
            )
            extension = await connection.execute(
                text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
            )
            outbox_columns = await connection.execute(
                text(
                    "SELECT column_name, data_type FROM information_schema.columns "
                    "WHERE table_name = 'outbox_events'"
                )
            )
            rag_columns = await connection.execute(
                text(
                    "SELECT column_name, udt_name FROM information_schema.columns "
                    "WHERE table_name = 'rag_documents'"
                )
            )
            index_rows = list(indexes)
            extension_rows = list(extension)
            outbox = {str(row[0]): str(row[1]) for row in outbox_columns}
            rag = {str(row[0]): str(row[1]) for row in rag_columns}
            return (
                {str(row[0]) for row in index_rows},
                str(extension_rows[0][0]) if extension_rows else "",
                {str(row[0]): str(row[1]) for row in index_rows},
                outbox,
                rag,
            )
    finally:
        await engine.dispose()


def test_outbox_vector_migration_is_reversible_with_hnsw_index(
    database_url: str,
) -> None:
    config = alembic_config(database_url)
    command.upgrade(config, "head")

    names = asyncio.run(table_names(database_url))
    assert {"outbox_events", "rag_documents"} <= names
    index_names, extension, index_defs, outbox_columns, rag_columns = asyncio.run(
        _inspect(database_url)
    )
    assert extension == "vector"
    assert "ix_outbox_events_processed_at_occurred_at" in index_names
    assert "ix_outbox_events_tree_id" in index_names
    assert "ix_rag_documents_tree_id" in index_names
    assert "ix_rag_documents_embedding_hnsw" in index_names
    assert "uq_rag_documents_tree_person_doc_type" in index_names
    hnsw_def = index_defs["ix_rag_documents_embedding_hnsw"].lower()
    assert "using hnsw" in hnsw_def
    assert "vector_cosine_ops" in hnsw_def
    assert outbox_columns["id"] == "uuid"
    assert outbox_columns["tree_id"] == "uuid"
    assert outbox_columns["type"] == "character varying"
    assert outbox_columns["payload"] == "jsonb"
    assert outbox_columns["occurred_at"] == "timestamp with time zone"
    assert outbox_columns["processed_at"] == "timestamp with time zone"
    assert outbox_columns["attempts"] == "integer"
    assert outbox_columns["last_error"] == "text"
    assert rag_columns["embedding"] == "vector"
    assert rag_columns["metadata"] == "jsonb"
    assert rag_columns["content"] == "text"
    assert rag_columns["doc_type"] == "varchar"

    command.downgrade(config, "0004_media_sources")
    downgraded = asyncio.run(table_names(database_url))
    assert "outbox_events" not in downgraded
    assert "rag_documents" not in downgraded
    assert "media_objects" in downgraded
    assert "source_citations" in downgraded

    command.upgrade(config, "head")
    assert {"outbox_events", "rag_documents"} <= asyncio.run(
        table_names(database_url)
    )
