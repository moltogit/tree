"""Infrastructure readiness checkers for PostgreSQL and Redis."""

import asyncio

import structlog
from redis import asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from tree_app.application.services.readiness import ReadinessService
from tree_app.domain.value_objects.readiness import CheckState
from tree_app.infrastructure.config import Settings, to_asyncpg_url

logger = structlog.get_logger(__name__)

DEFAULT_CHECK_TIMEOUT_SECONDS = 2.0


class DatabaseReadinessChecker:
    """Runs SELECT 1 over SQLAlchemy async with a short timeout."""

    def __init__(
        self,
        database_url: str,
        *,
        timeout: float = DEFAULT_CHECK_TIMEOUT_SECONDS,
    ) -> None:
        self.name = "database"
        self._database_url = database_url
        self._timeout = timeout

    async def check(self) -> CheckState:
        if not self._database_url.strip():
            return CheckState.SKIPPED

        engine: AsyncEngine | None = None
        try:
            engine = create_async_engine(
                to_asyncpg_url(self._database_url),
                pool_pre_ping=True,
            )
            async with asyncio.timeout(self._timeout):
                async with engine.connect() as connection:
                    await connection.execute(text("SELECT 1"))
        except Exception:
            logger.warning("database_readiness_check_failed", exc_info=True)
            return CheckState.ERROR
        finally:
            if engine is not None:
                await engine.dispose()
        return CheckState.OK


class RedisReadinessChecker:
    """Pings Redis with a short timeout."""

    def __init__(self, redis_url: str, *, timeout: float = DEFAULT_CHECK_TIMEOUT_SECONDS) -> None:
        self.name = "redis"
        self._redis_url = redis_url
        self._timeout = timeout

    async def check(self) -> CheckState:
        if not self._redis_url.strip():
            return CheckState.SKIPPED

        client: aioredis.Redis | None = None
        try:
            client = aioredis.from_url(  # type: ignore[no-untyped-call]
                self._redis_url,
                socket_connect_timeout=self._timeout,
                socket_timeout=self._timeout,
            )
            async with asyncio.timeout(self._timeout):
                await client.ping()
        except Exception:
            logger.warning("redis_readiness_check_failed", exc_info=True)
            return CheckState.ERROR
        finally:
            if client is not None:
                await client.aclose()
        return CheckState.OK


def build_readiness_service(settings: Settings) -> ReadinessService:
    """Wire infrastructure checkers into the application readiness service."""
    return ReadinessService(
        checkers=(
            DatabaseReadinessChecker(settings.database_url),
            RedisReadinessChecker(settings.redis_url),
        )
    )
