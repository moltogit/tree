"""PostgreSQL fixtures for load/performance tests.

Uses the same database resolution order as the integration suite:
``TREE_TEST_DATABASE_URL`` -> ``TREE_DATABASE_URL`` -> testcontainers.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import text

from tests.integration.helpers import normalize_async_url, run_migrations
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.models import (
    PersonModel,
    TreeModel,
    UnionChildModel,
    UnionModel,
    UnionPartnerModel,
)
from tree_app.infrastructure.db.wiring import (
    DatabaseResources,
    build_database_resources,
)

PERSON_COUNT = 5000
UNION_COUNT = 2500
_TRUNCATE_SQL = text(
    "TRUNCATE TABLE rag_documents, outbox_events, source_citations, "
    "media_objects, snapshots, share_links, undo_entries, "
    "union_children, union_partners, unions, persons, trees "
    "RESTART IDENTITY CASCADE"
)


@dataclass(frozen=True, slots=True)
class LoadDataset:
    """Seeded large tree and the resources used to build the app."""

    resources: DatabaseResources
    database_url: str
    tree_id: UUID
    person_ids: list[UUID]
    union_ids: list[UUID]


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    explicit = os.getenv("TREE_TEST_DATABASE_URL") or os.getenv(
        "TREE_DATABASE_URL"
    )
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
async def load_db(database_url: str) -> AsyncIterator[DatabaseResources]:
    settings = Settings(
        _env_file=None,
        env="test",
        database_url=database_url,
        database_pool_size=8,
        database_echo=False,
    )
    resources = build_database_resources(settings)
    async with resources.engine.begin() as connection:
        await connection.execute(_TRUNCATE_SQL)
    try:
        yield resources
    finally:
        async with resources.engine.begin() as connection:
            await connection.execute(_TRUNCATE_SQL)
        await resources.dispose()


async def _seed_large_tree(
    resources: DatabaseResources, database_url: str
) -> LoadDataset:
    tree_id = UUID(int=1_000_000)
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    person_ids = [UUID(int=2_000_000 + index) for index in range(PERSON_COUNT)]
    union_ids = [UUID(int=3_000_000 + index) for index in range(UNION_COUNT)]

    person_rows = [
        {
            "id": person_id,
            "tree_id": tree_id,
            "display_name": f"Persona {index:05d}",
            "gender": "female" if index % 2 == 0 else "male",
            "is_deleted": False,
            "created_at": now,
            "updated_at": now,
        }
        for index, person_id in enumerate(person_ids)
    ]
    union_rows = [
        {
            "id": union_id,
            "tree_id": tree_id,
            "created_at": now,
            "updated_at": now,
        }
        for union_id in union_ids
    ]
    partner_rows: list[dict[str, object]] = []
    child_rows: list[dict[str, object]] = []
    for index, union_id in enumerate(union_ids):
        first = person_ids[2 * index]
        second = person_ids[2 * index + 1]
        partner_rows.append(
            {
                "union_id": union_id,
                "person_id": first,
                "position": 0,
            }
        )
        partner_rows.append(
            {
                "union_id": union_id,
                "person_id": second,
                "position": 1,
            }
        )
        next_index = 2 * index + 2
        if next_index < PERSON_COUNT:
            child_rows.append(
                {
                    "union_id": union_id,
                    "child_id": person_ids[next_index],
                    "position": 0,
                }
            )

    async with resources.engine.begin() as connection:
        await connection.execute(
            TreeModel.__table__.insert(),
            {
                "id": tree_id,
                "name": "Load test tree",
                "created_at": now,
                "updated_at": now,
            },
        )
        await connection.execute(PersonModel.__table__.insert(), person_rows)
        await connection.execute(UnionModel.__table__.insert(), union_rows)
        await connection.execute(
            UnionPartnerModel.__table__.insert(), partner_rows
        )
        await connection.execute(
            UnionChildModel.__table__.insert(), child_rows
        )
    return LoadDataset(
        resources=resources,
        database_url=database_url,
        tree_id=tree_id,
        person_ids=person_ids,
        union_ids=union_ids,
    )


@pytest.fixture
async def load_dataset(
    load_db: DatabaseResources, database_url: str
) -> LoadDataset:
    return await _seed_large_tree(load_db, database_url)
