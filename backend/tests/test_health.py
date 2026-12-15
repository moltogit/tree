from fastapi import FastAPI

from tests.fakes import FakeChecker, get
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain.value_objects.readiness import CheckState
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http import create_app


def _settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


def _app_with_checkers(*checkers: FakeChecker, **settings_overrides: object) -> FastAPI:
    return create_app(
        settings=_settings(**settings_overrides),
        readiness_service=ReadinessService(checkers),
    )


async def test_health_returns_contract_schema() -> None:
    app = _app_with_checkers(FakeChecker("database"), FakeChecker("redis"))

    response = await get(app, "/api/v1/health")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"status": "ok", "service": "tree-api", "version": "0.0.1"}


async def test_health_adds_security_headers() -> None:
    app = _app_with_checkers(FakeChecker("database"))

    response = await get(app, "/api/v1/health")

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


async def test_security_headers_can_be_disabled() -> None:
    app = _app_with_checkers(FakeChecker("database"), security_headers=False)

    response = await get(app, "/api/v1/health")

    assert "X-Content-Type-Options" not in response.headers
    assert "X-Frame-Options" not in response.headers


async def test_ready_ok_and_skipped_dependencies() -> None:
    checker_db = FakeChecker("database", CheckState.OK)
    checker_redis = FakeChecker("redis", CheckState.SKIPPED)
    app = _app_with_checkers(checker_db, checker_redis)

    response = await get(app, "/api/v1/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"database": "ok", "redis": "skipped"},
    }
    assert checker_db.calls == 1
    assert checker_redis.calls == 1


async def test_ready_degraded_returns_problem_details_503() -> None:
    app = _app_with_checkers(
        FakeChecker("database", CheckState.OK),
        FakeChecker("redis", CheckState.ERROR),
    )

    response = await get(app, "/api/v1/ready")

    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body == {
        "type": "about:blank",
        "title": "Service Unavailable",
        "status": 503,
        "detail": "Service not ready: redis",
        "instance": "/api/v1/ready",
    }


async def test_ready_handles_checker_exception_as_degraded() -> None:
    app = _app_with_checkers(
        FakeChecker("database", RuntimeError("boom")),
        FakeChecker("redis", CheckState.OK),
    )

    response = await get(app, "/api/v1/ready")

    assert response.status_code == 503
    assert response.json()["detail"] == "Service not ready: database"


async def test_default_app_does_not_connect_on_startup() -> None:
    app = create_app(settings=_settings(database_url="", redis_url=""))

    response = await get(app, "/api/v1/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"database": "skipped", "redis": "skipped"},
    }


async def test_custom_api_prefix_and_docs() -> None:
    app = _app_with_checkers(FakeChecker("database"), api_prefix="api/v9/")

    health = await get(app, "/api/v9/health")
    docs = await get(app, "/docs")
    openapi = await get(app, "/openapi.json")

    assert health.status_code == 200
    assert docs.status_code == 200
    assert openapi.status_code == 200
    assert "/api/v9/health" in openapi.json()["paths"]
    assert "/api/v9/ready" in openapi.json()["paths"]


async def test_root_prefix_handling() -> None:
    app = _app_with_checkers(FakeChecker("database"), api_prefix="/")

    response = await get(app, "/health")

    assert response.status_code == 200


def test_main_module_exposes_app() -> None:
    from tree_app.infrastructure.http import main

    assert main.app.title == "Tree API"
    assert main.app.version == "0.0.1"
