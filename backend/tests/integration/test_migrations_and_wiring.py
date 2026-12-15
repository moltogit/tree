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
    asyncio.run(resources.dispose())
