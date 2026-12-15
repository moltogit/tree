from tests.fakes import FakeChecker
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain.value_objects.readiness import CheckState, ReadinessState
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.readiness import (
    DatabaseReadinessChecker,
    RedisReadinessChecker,
    build_readiness_service,
)


async def test_service_reports_ready_when_no_errors() -> None:
    service = ReadinessService(
        [FakeChecker("database", CheckState.OK), FakeChecker("redis", CheckState.SKIPPED)]
    )

    report = await service.check()

    assert report.status is ReadinessState.READY
    assert report.checks == {"database": CheckState.OK, "redis": CheckState.SKIPPED}


async def test_service_reports_degraded_on_error() -> None:
    service = ReadinessService(
        [FakeChecker("database", CheckState.OK), FakeChecker("redis", CheckState.ERROR)]
    )

    report = await service.check()

    assert report.status is ReadinessState.DEGRADED
    assert report.checks["redis"] is CheckState.ERROR


async def test_service_catches_checker_exceptions() -> None:
    checker = FakeChecker("database", ValueError("broken"))
    service = ReadinessService([checker])

    report = await service.check()

    assert report.status is ReadinessState.DEGRADED
    assert report.checks == {"database": CheckState.ERROR}
    assert checker.calls == 1


async def test_service_with_no_checkers_is_ready() -> None:
    report = await ReadinessService([]).check()

    assert report.status is ReadinessState.READY
    assert report.checks == {}


async def test_build_readiness_service_skips_empty_dsns() -> None:
    settings = Settings(
        _env_file=None,
        database_url="",
        redis_url="   ",
    )
    service = build_readiness_service(settings)

    report = await service.check()

    assert report.status is ReadinessState.READY
    assert report.checks == {
        "database": CheckState.SKIPPED,
        "redis": CheckState.SKIPPED,
    }


async def test_database_checker_invalid_url_returns_error() -> None:
    checker = DatabaseReadinessChecker("not-a-valid-url", timeout=0.05)

    assert checker.name == "database"
    assert await checker.check() is CheckState.ERROR


async def test_database_checker_unreachable_returns_error() -> None:
    checker = DatabaseReadinessChecker(
        "postgresql+asyncpg://tree:tree@127.0.0.1:1/tree", timeout=0.1
    )

    assert await checker.check() is CheckState.ERROR


async def test_redis_checker_invalid_url_returns_error() -> None:
    checker = RedisReadinessChecker("not-a-valid-url", timeout=0.05)

    assert checker.name == "redis"
    assert await checker.check() is CheckState.ERROR


async def test_redis_checker_unreachable_returns_error() -> None:
    checker = RedisReadinessChecker("redis://127.0.0.1:1/0", timeout=0.1)

    assert await checker.check() is CheckState.ERROR
