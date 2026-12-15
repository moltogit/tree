"""Fixtures for PostgreSQL integration tests."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator

import pytest
from sqlalchemy import text

from tests.integration.helpers import normalize_async_url, run_migrations
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.wiring import (
    DatabaseResources,
    build_database_resources,
)


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    explicit = os.getenv("TREE_TEST_DATABASE_URL") or os.getenv("TREE_DATABASE_URL")
    if explicit:
        url = normalize_async_url(explicit)
        run_migrations(url, "head")
        yield url
        return

    from testcontainers.postgres import PostgresContainer

    container = PostgresContainer("pgvector/pgvector:pg16")
    container.start()
    try:
        url = normalize_async_url(container.get_connection_url())
        run_migrations(url, "head")
        yield url
    finally:
        container.stop()


@pytest.fixture
async def db(database_url: str) -> AsyncIterator[DatabaseResources]:
    settings = Settings(
        env="test",
        database_url=database_url,
        database_pool_size=2,
        database_echo=False,
    )
    resources = build_database_resources(settings)
    async with resources.engine.begin() as connection:
        await connection.execute(
            text(
                "TRUNCATE TABLE rag_documents, outbox_events, source_citations, "
                "media_objects, snapshots, share_links, undo_entries, "
                "union_children, union_partners, unions, persons, trees "
                "RESTART IDENTITY CASCADE"
            )
        )
    try:
        yield resources
    finally:
        await resources.dispose()
