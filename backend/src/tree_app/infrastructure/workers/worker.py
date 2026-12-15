"""ARQ worker entrypoint: periodically drains the transactional outbox."""

from __future__ import annotations

from typing import Any, ClassVar

from arq import cron
from arq.connections import RedisSettings

from tree_app.infrastructure.config import get_settings
from tree_app.infrastructure.db.wiring import DatabaseResources, build_database_resources
from tree_app.infrastructure.logging import configure_logging


def _redis_settings() -> RedisSettings:
    url = get_settings().redis_url.strip()
    if not url:
        return RedisSettings()
    return RedisSettings.from_dsn(url)


async def process_outbox_task(ctx: dict[str, Any]) -> int:
    """Drain pending outbox events once, using startup resources when present."""
    resources: DatabaseResources | None = ctx.get("resources")
    if resources is not None:
        return await resources.outbox_processor.process_pending()
    fallback = build_database_resources(get_settings())
    try:
        return await fallback.outbox_processor.process_pending()
    finally:
        await fallback.dispose()


async def on_startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    configure_logging(settings)
    ctx["resources"] = build_database_resources(settings)


async def on_shutdown(ctx: dict[str, Any]) -> None:
    resources: DatabaseResources | None = ctx.get("resources")
    if resources is not None:
        await resources.dispose()


class WorkerSettings:
    """Importable ARQ configuration (no engine or Redis connection on import)."""

    functions: ClassVar[list[Any]] = [process_outbox_task]
    cron_jobs: ClassVar[list[Any]] = [
        cron(process_outbox_task, minute=set(range(60)))
    ]
    redis_settings = _redis_settings()
    on_startup = on_startup
    on_shutdown = on_shutdown
    queue_name = "tree:outbox"
    max_jobs = 4
    job_timeout = 120
