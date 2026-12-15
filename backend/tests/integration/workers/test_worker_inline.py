"""Integration tests for inline outbox relay wiring and ARQ task execution."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from tree_app.application.services.readiness import ReadinessService
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http import create_app
from tree_app.infrastructure.workers.worker import process_outbox_task

if TYPE_CHECKING:
    from tree_app.infrastructure.db.wiring import DatabaseResources


class _RelayProcessor:
    def __init__(self) -> None:
        self.calls = 0
        self.processed = asyncio.Event()

    async def process_pending(self, limit: int = 20) -> int:
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("transient outage")
        self.processed.set()
        return 1


async def test_inline_relay_runs_worker_and_survives_errors() -> None:
    processor = _RelayProcessor()
    settings = Settings(
        _env_file=None,
        env="development",
        database_url="",
        redis_url="",
        outbox_inline_relay=True,
        outbox_poll_interval=0.01,
    )
    app = create_app(
        settings=settings,
        readiness_service=ReadinessService([]),
        outbox_processor=processor,  # type: ignore[arg-type]
    )
    async with app.router.lifespan_context(app):
        await asyncio.wait_for(processor.processed.wait(), timeout=3.0)
    assert processor.calls >= 2


async def test_inline_relay_is_disabled_in_test_environment() -> None:
    processor = _RelayProcessor()
    settings = Settings(
        _env_file=None,
        env="test",
        database_url="",
        redis_url="",
        outbox_inline_relay=True,
        outbox_poll_interval=0.01,
    )
    app = create_app(
        settings=settings,
        readiness_service=ReadinessService([]),
        outbox_processor=processor,  # type: ignore[arg-type]
    )
    async with app.router.lifespan_context(app):
        await asyncio.sleep(0.05)
    assert processor.calls == 0


async def test_create_app_exposes_vector_resources_and_disposes(
    database_url: str,
) -> None:
    settings = Settings(
        _env_file=None,
        env="test",
        database_url=database_url,
        database_pool_size=2,
        outbox_inline_relay=True,
    )
    app = create_app(settings=settings, readiness_service=ReadinessService([]))
    resources = app.state.database_resources
    assert resources is not None
    assert app.state.embedding_provider is resources.embedding_provider
    assert app.state.vector_store is resources.vector_store
    assert app.state.outbox_processor is resources.outbox_processor
    async with app.router.lifespan_context(app):
        pass


async def test_process_outbox_task_drains_events_with_resources(
    db: DatabaseResources,
) -> None:
    tree = (await db.tree_service.create_tree()).tree
    root = (await db.tree_service.get_subgraph(tree.id)).persons[0]
    ctx: dict[str, Any] = {"resources": db}
    processed = await process_outbox_task(ctx)
    assert processed >= 1
    assert await db.vector_store.get_document(tree.id, root.id) is not None
    assert await process_outbox_task(ctx) == 0
