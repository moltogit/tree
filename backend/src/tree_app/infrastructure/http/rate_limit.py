"""Per-client rate limiting middleware with Redis and in-memory fallbacks."""

from __future__ import annotations

import asyncio
import importlib
import inspect
import math
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, Protocol

import structlog
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

from tree_app.infrastructure.http.errors import problem_response

logger = structlog.get_logger(__name__)

_REDIS_RETRY_COOLDOWN_SECONDS = 30.0
_CLIENT_ID_MAX_LENGTH = 128


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    """Outcome of one rate-limit check."""

    allowed: bool
    limit: int
    remaining: int
    retry_after: int


class RateLimiterBackend(Protocol):
    """Async limiter contract used by :class:`RateLimitMiddleware`."""

    async def check(self, client_id: str) -> RateLimitDecision: ...


class InMemorySlidingWindowLimiter:
    """Thread-safe sliding-window limiter backed by client timestamp deques."""

    def __init__(
        self,
        limit: int,
        *,
        window_seconds: float = 60.0,
        cleanup_interval: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limit = limit
        self._window_seconds = window_seconds
        self._cleanup_interval = cleanup_interval
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._last_cleanup = self._clock()

    def reset(self) -> None:
        """Drop all in-memory state (used by tests)."""
        with self._lock:
            self._hits.clear()
            self._last_cleanup = self._clock()

    def check_sync(self, client_id: str) -> RateLimitDecision:
        """Perform a synchronous sliding-window check."""
        if self._limit <= 0:
            return RateLimitDecision(True, max(0, self._limit), 0, 0)
        now = self._clock()
        with self._lock:
            self._maybe_cleanup(now)
            hits = self._hits.get(client_id)
            if hits is None:
                hits = deque()
                self._hits[client_id] = hits
            cutoff = now - self._window_seconds
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= self._limit:
                retry_after = max(
                    1, math.ceil(hits[0] + self._window_seconds - now)
                )
                return RateLimitDecision(False, self._limit, 0, retry_after)
            hits.append(now)
            remaining = max(0, self._limit - len(hits))
            return RateLimitDecision(True, self._limit, remaining, 0)

    async def check(self, client_id: str) -> RateLimitDecision:
        return self.check_sync(client_id)

    def _maybe_cleanup(self, now: float) -> None:
        if now - self._last_cleanup < self._cleanup_interval:
            return
        self._last_cleanup = now
        cutoff = now - self._window_seconds
        for key in list(self._hits):
            hits = self._hits[key]
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if not hits:
                del self._hits[key]


class RateLimiter:
    """Rate limiter using Redis when configured, falling back to memory.

    Redis stores a per-client, per-minute atomic counter (``INCR`` and
    ``EXPIRE 60``) with a short socket timeout. If Redis is unavailable or the
    URL is blank, a local sliding-window limiter keeps enforcing the configured
    limit without breaking requests.
    """

    def __init__(
        self,
        limit: int,
        *,
        redis_url: str = "",
        window_seconds: int = 60,
        redis_timeout: float = 0.25,
        clock: Callable[[], float] = time.time,
        redis_client: Any | None = None,
    ) -> None:
        self._limit = limit
        self._redis_url = redis_url.strip()
        self._window_seconds = max(1, int(window_seconds))
        self._redis_timeout = redis_timeout
        self._clock = clock
        self._memory = InMemorySlidingWindowLimiter(
            limit, window_seconds=float(self._window_seconds)
        )
        self._redis_client: Any | None = redis_client
        self._redis_disabled_until = 0.0

    def _get_redis_client(self) -> Any | None:
        if self._redis_client is not None:
            return self._redis_client
        if not self._redis_url:
            return None
        try:
            redis_asyncio: Any = importlib.import_module("redis.asyncio")
        except Exception:
            return None
        self._redis_client = redis_asyncio.from_url(
            self._redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=self._redis_timeout,
            socket_timeout=self._redis_timeout,
        )
        return self._redis_client

    async def _check_redis(self, client_id: str) -> RateLimitDecision:
        client = self._get_redis_client()
        if client is None:
            raise RuntimeError("Redis client is unavailable")
        minute_bucket = int(self._clock() // self._window_seconds)
        key = f"tree:rate_limit:{client_id}:{minute_bucket}"
        raw_count = await asyncio.wait_for(
            client.incr(key), timeout=self._redis_timeout
        )
        count = int(raw_count)
        if count == 1:
            await asyncio.wait_for(
                client.expire(key, self._window_seconds),
                timeout=self._redis_timeout,
            )
        if count > self._limit:
            now = self._clock()
            seconds_left = self._window_seconds - (
                now % self._window_seconds
            )
            retry_after = max(1, math.ceil(seconds_left))
            return RateLimitDecision(False, self._limit, 0, retry_after)
        return RateLimitDecision(
            True, self._limit, max(0, self._limit - count), 0
        )

    async def check(self, client_id: str) -> RateLimitDecision:
        """Check and consume one request slot for ``client_id``."""
        if self._limit <= 0:
            return RateLimitDecision(True, max(0, self._limit), 0, 0)
        use_redis = bool(self._redis_url) or self._redis_client is not None
        if use_redis and time.monotonic() >= self._redis_disabled_until:
            try:
                return await self._check_redis(client_id)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._redis_disabled_until = (
                    time.monotonic() + _REDIS_RETRY_COOLDOWN_SECONDS
                )
                logger.warning(
                    "rate_limit_redis_fallback", error=str(exc)
                )
        return await self._memory.check(client_id)

    async def aclose(self) -> None:
        """Close any open Redis client resources."""
        client = self._redis_client
        self._redis_client = None
        if client is None:
            return
        close = getattr(client, "aclose", None) or getattr(
            client, "close", None
        )
        if callable(close):
            result = close()
            if inspect.isawaitable(result):
                await result


def build_exempt_paths(api_prefix: str) -> frozenset[str]:
    """Build the set of route paths exempt from rate limiting."""
    cleaned = api_prefix.strip()
    prefix = "" if not cleaned or cleaned == "/" else "/" + cleaned.strip("/")
    paths = {"/metrics", "/health", "/ready"}
    if prefix:
        paths.add(f"{prefix}/health")
        paths.add(f"{prefix}/ready")
    return frozenset(paths)


def _client_identifier(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first[:_CLIENT_ID_MAX_LENGTH]
    if request.client is not None and request.client.host:
        return request.client.host[:_CLIENT_ID_MAX_LENGTH]
    return "unknown"


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Enforce per-client rate limits and return ProblemDetails 429 responses."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        limiter: RateLimiterBackend,
        exempt_paths: Iterable[str],
    ) -> None:
        super().__init__(app)
        self._limiter = limiter
        self._exempt_paths = frozenset(exempt_paths)

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        path = request.url.path
        normalized_path = path.rstrip("/") or "/"
        if (
            request.method.upper() == "OPTIONS"
            or normalized_path in self._exempt_paths
        ):
            return await call_next(request)
        client_id = _client_identifier(request)
        try:
            decision = await self._limiter.check(client_id)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("rate_limit_check_failed", exc_info=True)
            return await call_next(request)
        if not decision.allowed:
            headers = {
                "Retry-After": str(decision.retry_after),
                "X-RateLimit-Limit": str(decision.limit),
                "X-RateLimit-Remaining": "0",
            }
            return problem_response(
                status_code=429,
                title="Too Many Requests",
                detail="Rate limit exceeded. Try again later.",
                instance=request.url.path,
                code="rate_limited",
                headers=headers,
            )
        response = await call_next(request)
        response.headers.setdefault("X-RateLimit-Limit", str(decision.limit))
        response.headers.setdefault(
            "X-RateLimit-Remaining", str(decision.remaining)
        )
        return response


__all__ = [
    "InMemorySlidingWindowLimiter",
    "RateLimitDecision",
    "RateLimitMiddleware",
    "RateLimiter",
    "RateLimiterBackend",
    "build_exempt_paths",
]
