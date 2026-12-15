"""Tests for per-client rate limiting middleware and backends."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from tests.fakes import get
from tree_app.application.services.readiness import ReadinessService
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http import create_app
from tree_app.infrastructure.http.rate_limit import (
    InMemorySlidingWindowLimiter,
    RateLimitDecision,
    RateLimiter,
    RateLimitMiddleware,
    build_exempt_paths,
)


class _FakeRedis:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.counts: dict[str, int] = {}
        self.expires: list[tuple[str, int]] = []
        self.closed = False

    async def incr(self, key: str) -> int:
        if self.fail:
            raise ConnectionError("redis down")
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    async def expire(self, key: str, seconds: int) -> bool:
        if self.fail:
            raise ConnectionError("redis down")
        self.expires.append((key, seconds))
        return True

    async def aclose(self) -> None:
        self.closed = True


class _FakeLimiter:
    def __init__(self, allowed: bool = False) -> None:
        self.allowed = allowed
        self.calls: list[str] = []

    async def check(self, client_id: str) -> RateLimitDecision:
        self.calls.append(client_id)
        return RateLimitDecision(self.allowed, 1, 0, 30)


def _app(**overrides: object) -> Any:
    options: dict[str, object] = {
        "database_url": "",
        "redis_url": "",
        "rate_limit_per_minute": 2,
    }
    options.update(overrides)
    return create_app(
        settings=Settings(_env_file=None, **options),  # type: ignore[arg-type]
        readiness_service=ReadinessService([]),
    )


async def test_third_rapid_request_returns_problem_details_429() -> None:
    app = _app()

    first = await get(app, "/api/v1/does-not-exist")
    second = await get(app, "/api/v1/does-not-exist")
    third = await get(app, "/api/v1/does-not-exist")

    assert first.status_code == 404
    assert second.status_code == 404
    assert first.headers["X-RateLimit-Limit"] == "2"
    assert first.headers["X-RateLimit-Remaining"] == "1"
    assert second.headers["X-RateLimit-Remaining"] == "0"
    assert third.status_code == 429
    assert third.headers["content-type"].startswith(
        "application/problem+json"
    )
    body = third.json()
    assert body["type"] == "about:blank"
    assert body["title"] == "Too Many Requests"
    assert body["status"] == 429
    assert body["code"] == "rate_limited"
    assert body["instance"] == "/api/v1/does-not-exist"
    assert "Rate limit" in body["detail"]
    assert int(third.headers["Retry-After"]) >= 1
    assert third.headers["X-RateLimit-Limit"] == "2"
    assert third.headers["X-RateLimit-Remaining"] == "0"
    assert third.headers["X-Correlation-ID"]
    assert third.headers["X-Content-Type-Options"] == "nosniff"


async def test_health_ready_metrics_and_preflight_are_exempt() -> None:
    app = _app(rate_limit_per_minute=1, api_prefix="/api/v1")

    for _ in range(2):
        assert (await get(app, "/api/v1/health")).status_code == 200
        assert (await get(app, "/api/v1/ready")).status_code == 200
        assert (await get(app, "/metrics")).status_code == 200

    first = await get(app, "/api/v1/does-not-exist")
    second = await get(app, "/api/v1/does-not-exist")
    assert first.status_code == 404
    assert second.status_code == 429

    # Exempt endpoints keep working after the client exhausted its budget.
    assert (await get(app, "/api/v1/health")).status_code == 200
    assert (await get(app, "/api/v1/ready")).status_code == 200
    assert (await get(app, "/metrics")).status_code == 200

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        preflight = await client.options(
            "/api/v1/trees",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
    assert preflight.status_code == 200
    assert (
        preflight.headers["access-control-allow-origin"]
        == "http://localhost:5173"
    )
    assert preflight.headers["Content-Security-Policy"]


@pytest.mark.parametrize("limit", [0, -1])
async def test_zero_or_negative_limit_disables_middleware(limit: int) -> None:
    app = _app(rate_limit_per_minute=limit)
    assert app.state.rate_limiter is None

    responses = [
        await get(app, "/api/v1/does-not-exist") for _ in range(4)
    ]
    assert all(response.status_code == 404 for response in responses)


async def test_forwarded_for_first_address_identifies_client() -> None:
    app = _app(rate_limit_per_minute=1)

    first = await get(
        app,
        "/api/v1/does-not-exist",
        headers={"X-Forwarded-For": "203.0.113.10, 10.0.0.1"},
    )
    second = await get(
        app,
        "/api/v1/does-not-exist",
        headers={"X-Forwarded-For": "203.0.113.10, 10.0.0.2"},
    )
    other = await get(
        app,
        "/api/v1/does-not-exist",
        headers={"X-Forwarded-For": "198.51.100.20"},
    )

    assert first.status_code == 404
    assert second.status_code == 429
    assert other.status_code == 404


async def test_redis_failure_falls_back_to_memory_without_500(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import redis.asyncio as redis_asyncio

    failing = _FakeRedis(fail=True)
    monkeypatch.setattr(
        redis_asyncio, "from_url", lambda *args, **kwargs: failing
    )
    app = create_app(
        settings=Settings(
            _env_file=None,
            database_url="",
            redis_url="redis://redis.invalid:6379/0",
            rate_limit_per_minute=2,
        ),
        readiness_service=ReadinessService([]),
    )

    first = await get(app, "/api/v1/does-not-exist")
    second = await get(app, "/api/v1/does-not-exist")
    third = await get(app, "/api/v1/does-not-exist")

    assert first.status_code == 404
    assert second.status_code == 404
    assert third.status_code == 429
    assert third.json()["code"] == "rate_limited"


async def test_fake_limiter_can_be_injected() -> None:
    limiter = _FakeLimiter(allowed=False)
    app = create_app(
        settings=Settings(
            _env_file=None,
            database_url="",
            redis_url="",
            rate_limit_per_minute=5,
        ),
        readiness_service=ReadinessService([]),
        rate_limiter=limiter,
    )

    response = await get(app, "/api/v1/does-not-exist")

    assert response.status_code == 429
    assert limiter.calls
    assert response.json()["code"] == "rate_limited"


async def test_injected_limiter_is_not_used_when_disabled() -> None:
    limiter = _FakeLimiter(allowed=False)
    app = create_app(
        settings=Settings(
            _env_file=None,
            database_url="",
            redis_url="",
            rate_limit_per_minute=0,
        ),
        readiness_service=ReadinessService([]),
        rate_limiter=limiter,
    )

    response = await get(app, "/api/v1/does-not-exist")

    assert response.status_code == 404
    assert limiter.calls == []


async def test_rate_limiter_uses_redis_incr_and_expire() -> None:
    fake = _FakeRedis()
    limiter = RateLimiter(
        2,
        redis_url="redis://unused:6379/0",
        redis_client=fake,
    )
    decisions = [await limiter.check("client-a") for _ in range(3)]

    assert [decision.allowed for decision in decisions] == [
        True,
        True,
        False,
    ]
    assert decisions[0].remaining == 1
    assert decisions[1].remaining == 0
    assert decisions[2].retry_after >= 1
    assert len(fake.expires) == 1
    assert fake.expires[0][1] == 60
    assert fake.expires[0][0].startswith("tree:rate_limit:client-a:")

    await limiter.aclose()
    assert fake.closed is True


async def test_rate_limiter_aclose_with_no_client_is_noop() -> None:
    limiter = RateLimiter(2, redis_url="")
    await limiter.aclose()


async def test_in_memory_limiter_window_and_cleanup() -> None:
    now = 1000.0

    def clock() -> float:
        return now

    limiter = InMemorySlidingWindowLimiter(
        2, window_seconds=60.0, cleanup_interval=10.0, clock=clock
    )
    first = await limiter.check("client")
    second = await limiter.check("client")
    now += 1.0
    denied = await limiter.check("client")
    assert first.allowed is True
    assert second.allowed is True
    assert denied.allowed is False
    assert denied.retry_after == 59
    now += 61.0
    allowed_again = await limiter.check("client")
    assert allowed_again.allowed is True
    # Trigger periodic cleanup for stale keys as well.
    now += 100.0
    assert (await limiter.check("other")).allowed is True
    now += 100.0
    await limiter.check("third")
    limiter.reset()
    assert (await limiter.check("other")).allowed is True


def test_exempt_paths_include_prefixes() -> None:
    paths = build_exempt_paths("api/v9/")
    assert "/metrics" in paths
    assert "/api/v9/health" in paths
    assert "/api/v9/ready" in paths
    assert "/health" in paths
    assert "/ready" in paths
    assert build_exempt_paths("/") == frozenset(
        {"/metrics", "/health", "/ready"}
    )


def test_rate_limit_middleware_fails_open_when_limiter_raises() -> None:
    from starlette.requests import Request
    from starlette.responses import PlainTextResponse

    class _BrokenLimiter:
        async def check(self, client_id: str) -> RateLimitDecision:
            raise RuntimeError("broken limiter")

    middleware = RateLimitMiddleware(
        app=None,  # type: ignore[arg-type]
        limiter=_BrokenLimiter(),
        exempt_paths=[],
    )
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/trees",
            "headers": [],
            "query_string": b"",
            "scheme": "http",
            "server": ("testserver", 80),
        }
    )

    async def call_next(request: Request) -> PlainTextResponse:
        return PlainTextResponse("ok")

    import asyncio

    response = asyncio.run(middleware.dispatch(request, call_next))
    assert response.status_code == 200
