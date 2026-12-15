from __future__ import annotations

import asyncio

from alembic import command
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integration.helpers import alembic_config, table_names
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.wiring import build_database_resources

_CORE_TABLES = {
    "trees",
    "persons",
    "unions",
    "union_partners",
    "union_children",
    "undo_entries",
    "share_links",
    "snapshots",
    "media_objects",
    "source_citations",
    "outbox_events",
    "rag_documents",
}


def test_migrations_upgrade_downgrade_upgrade_roundtrip(database_url: str) -> None:
    config = alembic_config(database_url)
    command.upgrade(config, "head")
    assert asyncio.run(table_names(database_url)) >= _CORE_TABLES

    command.downgrade(config, "base")
    assert not (_CORE_TABLES & asyncio.run(table_names(database_url)))

    command.upgrade(config, "head")
    names = asyncio.run(table_names(database_url))
    assert names >= _CORE_TABLES
    assert "alembic_version" in names


def test_migration_creates_indexes_and_timezone_columns(database_url: str) -> None:
    async def inspect() -> tuple[set[str], set[str]]:
        engine = create_async_engine(database_url)
        try:
            async with engine.connect() as connection:
                indexes = await connection.execute(
                    text(
                        "SELECT indexname FROM pg_indexes "
                        "WHERE schemaname = 'public'"
                    )
                )
                column_types = await connection.execute(
                    text(
                        "SELECT column_name, data_type FROM information_schema.columns "
                        "WHERE table_name = 'persons'"
                    )
                )
                index_names = {str(row[0]) for row in indexes}
                typed = {
                    f"{row[0]}:{row[1]}"
                    for row in column_types
                    if row[0]
                    in {
                        "created_at",
                        "updated_at",
                        "deleted_at",
                        "position_x",
                        "position_y",
                        "notes",
                    }
                }
                return index_names, typed
        finally:
            await engine.dispose()

    indexes, columns = asyncio.run(inspect())
    assert "ix_persons_tree_id" in indexes
    assert "ix_persons_tree_id_is_deleted" in indexes
    assert "ix_undo_entries_tree_id_created_at" in indexes
    assert "created_at:timestamp with time zone" in columns
    assert "deleted_at:timestamp with time zone" in columns
    assert "position_x:double precision" in columns
    assert "notes:text" in columns


def test_share_links_migration_is_reversible_and_has_expected_schema(
    database_url: str,
) -> None:
    config = alembic_config(database_url)
    command.upgrade(config, "head")

    command.downgrade(config, "0001_core_graph")
    downgraded = asyncio.run(table_names(database_url))
    assert "share_links" not in downgraded
    assert "trees" in downgraded

    command.upgrade(config, "head")
    assert "share_links" in asyncio.run(table_names(database_url))

    async def inspect() -> tuple[set[str], dict[str, str]]:
        engine = create_async_engine(database_url)
        try:
            async with engine.connect() as connection:
                indexes = await connection.execute(
                    text(
                        "SELECT indexname FROM pg_indexes "
                        "WHERE schemaname = 'public' AND tablename = 'share_links'"
                    )
                )
                columns = await connection.execute(
                    text(
                        "SELECT column_name, data_type FROM information_schema.columns "
                        "WHERE table_name = 'share_links'"
                    )
                )
                return (
                    {str(row[0]) for row in indexes},
                    {str(row[0]): str(row[1]) for row in columns},
                )
        finally:
            await engine.dispose()

    indexes, columns = asyncio.run(inspect())
    assert "ix_share_links_tree_id" in indexes
    assert "ix_share_links_token" in indexes
    assert columns["created_at"] == "timestamp with time zone"
    assert columns["expires_at"] == "timestamp with time zone"
    assert columns["revoked_at"] == "timestamp with time zone"
    assert columns["redact_living"] == "boolean"
    assert columns["token"] == "character varying"


def test_snapshots_migration_is_reversible_and_has_expected_schema(
    database_url: str,
) -> None:
    config = alembic_config(database_url)
    command.upgrade(config, "head")

    command.downgrade(config, "0002_share_links")
    downgraded = asyncio.run(table_names(database_url))
    assert "snapshots" not in downgraded
    assert "share_links" in downgraded
    assert "trees" in downgraded

    command.upgrade(config, "head")
    assert "snapshots" in asyncio.run(table_names(database_url))

    async def inspect() -> tuple[set[str], dict[str, str]]:
        engine = create_async_engine(database_url)
        try:
            async with engine.connect() as connection:
                indexes = await connection.execute(
                    text(
                        "SELECT indexname FROM pg_indexes "
                        "WHERE schemaname = 'public' AND tablename = 'snapshots'"
                    )
                )
                columns = await connection.execute(
                    text(
                        "SELECT column_name, data_type FROM information_schema.columns "
                        "WHERE table_name = 'snapshots'"
                    )
                )
                return (
                    {str(row[0]) for row in indexes},
                    {str(row[0]): str(row[1]) for row in columns},
                )
        finally:
            await engine.dispose()

    indexes, columns = asyncio.run(inspect())
    assert "ix_snapshots_tree_id_created_at" in indexes
    assert columns["id"] == "uuid"
    assert columns["tree_id"] == "uuid"
    assert columns["label"] == "character varying"
    assert columns["reason"] == "character varying"
    assert columns["created_at"] == "timestamp with time zone"
    assert columns["person_count"] == "integer"
    assert columns["union_count"] == "integer"
    assert columns["payload"] == "jsonb"


def test_database_resources_are_lazy_and_disposable() -> None:
    settings = Settings(
        env="test",
        database_url="postgresql://tree:tree@127.0.0.1:1/does_not_exist",
        database_pool_size=3,
    )
    resources = build_database_resources(settings)
    assert resources.engine.url.drivername == "postgresql+asyncpg"
    assert resources.tree_service is not None
    assert resources.session_factory is not None
    assert resources.share_service is not None
    assert resources.snapshot_service is not None
    assert resources.storage is not None
    assert resources.media_service is not None
    assert resources.source_service is not None
    assert resources.gedcom_service is not None
    assert resources.embedding_provider is not None
    assert resources.vector_store is not None
    assert resources.outbox_processor is not None
    asyncio.run(resources.dispose())


def test_media_sources_migration_is_reversible_and_has_expected_schema(
    database_url: str,
) -> None:
    config = alembic_config(database_url)
    command.upgrade(config, "head")

    command.downgrade(config, "0003_snapshots")
    downgraded = asyncio.run(table_names(database_url))
    assert "media_objects" not in downgraded
    assert "source_citations" not in downgraded
    assert "snapshots" in downgraded
    assert "trees" in downgraded

    command.upgrade(config, "head")
    names = asyncio.run(table_names(database_url))
    assert "media_objects" in names
    assert "source_citations" in names

    async def inspect() -> tuple[set[str], dict[str, str], dict[str, str]]:
        engine = create_async_engine(database_url)
        try:
            async with engine.connect() as connection:
                indexes = await connection.execute(
                    text(
                        "SELECT indexname FROM pg_indexes "
                        "WHERE schemaname = 'public' "
                        "AND tablename IN ('media_objects', 'source_citations')"
                    )
                )
                media_columns = await connection.execute(
                    text(
                        "SELECT column_name, data_type FROM information_schema.columns "
                        "WHERE table_name = 'media_objects'"
                    )
                )
                source_columns = await connection.execute(
                    text(
                        "SELECT column_name, data_type FROM information_schema.columns "
                        "WHERE table_name = 'source_citations'"
                    )
                )
                return (
                    {str(row[0]) for row in indexes},
                    {str(row[0]): str(row[1]) for row in media_columns},
                    {str(row[0]): str(row[1]) for row in source_columns},
                )
        finally:
            await engine.dispose()

    indexes, media_columns, source_columns = asyncio.run(inspect())
    assert "ix_media_objects_tree_id_person_id_role_status" in indexes
    assert "ix_media_objects_storage_key" in indexes
    assert "ix_source_citations_tree_id" in indexes
    assert "ix_source_citations_person_id" in indexes
    assert media_columns["id"] == "uuid"
    assert media_columns["size_bytes"] == "bigint"
    assert media_columns["created_at"] == "timestamp with time zone"
    assert media_columns["uploaded_at"] == "timestamp with time zone"
    assert media_columns["status"] == "character varying"
    assert source_columns["url"] == "text"
    assert source_columns["citation_text"] == "text"
    assert source_columns["created_at"] == "timestamp with time zone"
    assert source_columns["updated_at"] == "timestamp with time zone"
