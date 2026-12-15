"""Alembic async environment using application settings as URL fallback."""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from tree_app.infrastructure.config import get_settings, to_asyncpg_url
from tree_app.infrastructure.db.models import Base

# The Alembic proxy only exposes ``config`` while executing a command.
# Guarding it keeps this module importable without a database or Alembic context
# (the existing wave-0 smoke test imports it and expects target_metadata None).
config = getattr(context, "config", None)

if config is not None and config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata if config is not None else None

_DEFAULT_PLACEHOLDER_URL = "postgresql+asyncpg://tree:tree@localhost:5432/tree"


def _resolve_database_url() -> str:
    """Use an explicit Alembic config URL if provided, otherwise settings."""
    if config is not None:
        configured = config.get_main_option("sqlalchemy.url")
        if configured and configured != _DEFAULT_PLACEHOLDER_URL:
            return to_asyncpg_url(configured)
    return to_asyncpg_url(get_settings().database_url)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (emit SQL without a DB connection)."""
    context.configure(
        url=_resolve_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Create an async engine and run migrations."""
    if config is None:
        raise RuntimeError("Alembic context is not configured")
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = _resolve_database_url()
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode with an async engine."""
    asyncio.run(run_async_migrations())


if config is not None:
    if context.is_offline_mode():
        run_migrations_offline()
    else:
        run_migrations_online()
