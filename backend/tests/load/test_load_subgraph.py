"""Load and performance tests for 5,000-node trees.

These tests run against the real PostgreSQL fixture in CI (no skips). They use
the ASGI transport in-process so the measured round trip includes routing,
middleware, database access, domain mapping and response serialization.
"""

from __future__ import annotations

import asyncio
import math
import statistics
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI

from tests.load.conftest import LoadDataset
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain.analytics import KinshipLink, calculate_kinship
from tree_app.domain.entities.person import Person
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http import create_app


def _build_app(dataset: LoadDataset) -> FastAPI:
    settings = Settings(
        _env_file=None,
        env="test",
        database_url=dataset.database_url,
        database_pool_size=10,
        redis_url="",
        rate_limit_per_minute=0,
        log_level="WARNING",
    )
    return create_app(
        settings=settings,
        readiness_service=ReadinessService([]),
    )


@pytest.fixture
async def load_app(load_dataset: LoadDataset) -> AsyncIterator[FastAPI]:
    app = _build_app(load_dataset)
    try:
        yield app
    finally:
        resources = app.state.database_resources
        if resources is not None:
            await resources.dispose()


def _percentile(samples: list[float], fraction: float) -> float:
    ordered = sorted(samples)
    index = min(len(ordered) - 1, math.ceil(fraction * len(ordered)) - 1)
    return ordered[index]


async def test_full_subgraph_5000_nodes_p95_under_200ms(
    load_dataset: LoadDataset, load_app: FastAPI
) -> None:
    url = f"/api/v1/trees/{load_dataset.tree_id}/subgraph"
    transport = httpx.ASGITransport(app=load_app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://loadtest"
    ) as client:
        warmup = None
        for _ in range(5):
            warmup = await client.get(url)
            assert warmup.status_code == 200
        assert warmup is not None
        payload = warmup.json()
        assert len(payload["persons"]) == 5000
        assert len(payload["unions"]) == 2500
        assert len(payload["links"]) == 7498

        durations: list[float] = []
        for _ in range(25):
            started_at = time.perf_counter()
            response = await client.get(url)
            durations.append(time.perf_counter() - started_at)
            assert response.status_code == 200

    p50 = statistics.median(durations)
    p95 = _percentile(durations, 0.95)
    maximum = max(durations)
    print(
        f"\n[load] full subgraph 5000 persons: "
        f"p50={p50 * 1000:.1f}ms p95={p95 * 1000:.1f}ms "
        f"max={maximum * 1000:.1f}ms"
    )
    assert p95 < 0.200


async def test_ten_concurrent_subgraph_requests_are_stable(
    load_dataset: LoadDataset, load_app: FastAPI
) -> None:
    url = f"/api/v1/trees/{load_dataset.tree_id}/subgraph"
    transport = httpx.ASGITransport(app=load_app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://loadtest", timeout=10.0
    ) as client:
        warmup = await client.get(url)
        assert warmup.status_code == 200
        started_at = time.perf_counter()
        responses = await asyncio.gather(
            *(client.get(url) for _ in range(10))
        )
        elapsed = time.perf_counter() - started_at

    assert all(response.status_code == 200 for response in responses)
    assert all(len(response.content) > 100_000 for response in responses)
    print(f"\n[load] 10 concurrent subgraph requests: {elapsed * 1000:.1f}ms")
    assert elapsed < 2.0


def test_kinship_chain_of_5000_persons_under_200ms() -> None:
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    tree_id = UUID(int=9_000_000)
    person_ids = [UUID(int=9_100_000 + index) for index in range(5000)]
    persons = {
        person_id: Person(
            id=person_id,
            tree_id=tree_id,
            display_name=f"Persona {index:04d}",
            created_at=now,
            updated_at=now,
        )
        for index, person_id in enumerate(person_ids)
    }
    links = [
        KinshipLink(
            source_id=person_ids[index],
            target_id=person_ids[index + 1],
            kind="parent_child",
            link_id=f"parent-child-{index:04d}",
        )
        for index in range(len(person_ids) - 1)
    ]

    baseline = calculate_kinship(
        person_ids[0], person_ids[-1], persons, links
    )
    assert baseline.related is True
    assert baseline.degree == 4999

    durations: list[float] = []
    for _ in range(20):
        started_at = time.perf_counter()
        result = calculate_kinship(
            person_ids[0], person_ids[-1], persons, links
        )
        durations.append(time.perf_counter() - started_at)
        assert result.related is True

    p50 = statistics.median(durations)
    p95 = _percentile(durations, 0.95)
    maximum = max(durations)
    print(
        f"\n[load] kinship chain 5000 persons: "
        f"p50={p50 * 1000:.1f}ms p95={p95 * 1000:.1f}ms "
        f"max={maximum * 1000:.1f}ms"
    )
    assert p95 < 0.200
