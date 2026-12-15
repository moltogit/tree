"""Unit tests for the importable ARQ worker module."""

from __future__ import annotations

from typing import Any

import pytest

from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.workers import worker as worker_module
from tree_app.infrastructure.workers.worker import (
    WorkerSettings,
    on_shutdown,
    on_startup,
    process_outbox_task,
)


class _FakeProcessor:
    def __init__(self) -> None:
        self.calls: list[int] = []

    async def process_pending(self, limit: int = 20) -> int:
        self.calls.append(limit)
        return 2


class _FakeResources:
    def __init__(self) -> None:
        self.outbox_processor = _FakeProcessor()
        self.disposed = False

    async def dispose(self) -> None:
        self.disposed = True


async def test_process_outbox_task_uses_ctx_resources() -> None:
    resources = _FakeResources()
    ctx: dict[str, Any] = {"resources": resources}
    result = await process_outbox_task(ctx)
    assert result == 2
    assert resources.outbox_processor.calls == [20]
    assert resources.disposed is False


async def test_process_outbox_task_builds_and_disposes_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resources = _FakeResources()
    monkeypatch.setattr(
        worker_module,
        "build_database_resources",
        lambda settings: resources,
    )
    result = await process_outbox_task({})
    assert result == 2
    assert resources.outbox_processor.calls == [20]
    assert resources.disposed is True


async def test_startup_and_shutdown_manage_resources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resources = _FakeResources()
    settings = Settings(_env_file=None, env="test")
    monkeypatch.setattr(worker_module, "get_settings", lambda: settings)
    monkeypatch.setattr(worker_module, "configure_logging", lambda value: None)
    monkeypatch.setattr(
        worker_module,
        "build_database_resources",
        lambda value: resources,
    )
    ctx: dict[str, Any] = {}
    await on_startup(ctx)
    assert ctx["resources"] is resources
    await on_shutdown(ctx)
    assert resources.disposed is True
    await on_shutdown({})


def test_worker_settings_are_importable_without_connections() -> None:
    assert process_outbox_task in WorkerSettings.functions
    assert len(WorkerSettings.cron_jobs) == 1
    assert WorkerSettings.on_startup is on_startup
    assert WorkerSettings.on_shutdown is on_shutdown
    assert WorkerSettings.redis_settings.host
    assert WorkerSettings.queue_name == "tree:outbox"


def test_redis_settings_falls_back_when_url_blank(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(_env_file=None, redis_url="")
    monkeypatch.setattr(worker_module, "get_settings", lambda: settings)
    redis_settings = worker_module._redis_settings()
    assert redis_settings.host == "localhost"
