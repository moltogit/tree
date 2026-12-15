"""Tests for Prometheus metrics registry, middleware and endpoint."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel
from starlette.requests import Request

from tests.fakes import get, post
from tree_app.application.services.graph_service import TreeService
from tree_app.application.services.readiness import ReadinessService
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http import create_app
from tree_app.infrastructure.observability.metrics import (
    METRICS,
    METRICS_CONTENT_TYPE,
    MetricsMiddleware,
    MetricsRegistry,
    normalize_method,
    record_ai_query,
    record_outbox_event_processed,
    render_metrics,
    reset_metrics,
    set_outbox_pending_events,
)


@pytest.fixture(autouse=True)
def _clean_metrics() -> Iterator[None]:
    reset_metrics()
    yield
    reset_metrics()


def _app(**overrides: object) -> FastAPI:
    return create_app(
        settings=Settings(
            _env_file=None,
            database_url="",
            redis_url="",
            rate_limit_per_minute=0,
            **overrides,  # type: ignore[arg-type]
        ),
        readiness_service=ReadinessService([]),
    )


class _FakeTreeService:
    async def list_trees(self) -> list[object]:
        return []


class _Payload(BaseModel):
    age: int


def test_render_fresh_metrics_has_help_type_and_build_info() -> None:
    text = render_metrics()

    assert "# HELP tree_build_info" in text
    assert "# TYPE tree_build_info gauge" in text
    assert 'tree_build_info{version="0.0.1"} 1' in text
    assert "# HELP tree_http_requests_total" in text
    assert "# TYPE tree_http_requests_total counter" in text
    assert "# HELP tree_http_request_duration_seconds" in text
    assert "# TYPE tree_http_request_duration_seconds histogram" in text
    assert "# TYPE tree_outbox_events_processed_total counter" in text
    assert "# TYPE tree_ai_queries_total counter" in text
    assert "# TYPE tree_outbox_pending_events gauge" in text


def test_normalize_method_and_escaping() -> None:
    assert normalize_method("get") == "GET"
    assert normalize_method("PROPFIND") == "OTHER"
    assert normalize_method(None) == "OTHER"
    assert normalize_method("  ") == "OTHER"

    registry = MetricsRegistry()
    registry.record_http_request(
        "GET", '/api/v1/"quoted"\nline', 200, 0.004
    )
    registry.record_http_request(
        "GET", '/api/v1/"quoted"\nline', 200, 0.2
    )
    registry.record_http_request("WEIRD", "/x", 500, 12.0)
    text = registry.render()

    escaped_path = '/api/v1/\\"quoted\\"\\nline'
    assert (
        'tree_http_requests_total{method="GET",'
        f'path="{escaped_path}",status="200"}} 2'
    ) in text
    assert (
        'tree_http_requests_total{method="OTHER",path="/x",status="500"} 1'
    ) in text
    assert (
        'tree_http_request_duration_seconds_bucket{le="0.005",'
        f'method="GET",path="{escaped_path}"}} 1'
    ) in text
    assert (
        'tree_http_request_duration_seconds_bucket{le="0.25",'
        f'method="GET",path="{escaped_path}"}} 2'
    ) in text
    assert (
        'tree_http_request_duration_seconds_count{method="GET",'
        f'path="{escaped_path}"}} 2'
    ) in text
    assert (
        'tree_http_request_duration_seconds_bucket{le="10",'
        'method="OTHER",path="/x"} 0'
    ) in text
    assert (
        'tree_http_request_duration_seconds_bucket{le="+Inf",'
        'method="OTHER",path="/x"} 1'
    ) in text


async def test_metrics_endpoint_exposes_prometheus_format_and_counts_requests() -> None:
    app = create_app(
        settings=Settings(
            _env_file=None,
            database_url="",
            redis_url="",
            rate_limit_per_minute=0,
        ),
        readiness_service=ReadinessService([]),
        tree_service=cast(TreeService, cast(Any, _FakeTreeService())),
    )
    assert app.state.metrics is METRICS

    health = await get(app, "/api/v1/health")
    trees = await get(app, "/api/v1/trees")
    missing = await get(app, "/api/v1/does-not-exist")
    metrics = await get(app, "/metrics")

    assert health.status_code == 200
    assert trees.status_code == 200
    assert missing.status_code == 404
    assert metrics.status_code == 200
    assert metrics.headers["content-type"] == METRICS_CONTENT_TYPE
    assert metrics.headers["content-type"] == (
        "text/plain; version=0.0.4; charset=utf-8"
    )
    body = metrics.text
    assert "# HELP tree_http_requests_total" in body
    assert "# TYPE tree_http_requests_total counter" in body
    assert (
        'tree_http_requests_total{method="GET",'
        'path="/api/v1/health",status="200"} 1'
    ) in body
    assert (
        'tree_http_requests_total{method="GET",'
        'path="/api/v1/trees",status="200"} 1'
    ) in body
    assert (
        'tree_http_requests_total{method="GET",'
        'path="/api/v1/does-not-exist",status="404"} 1'
    ) in body
    assert (
        'tree_http_request_duration_seconds_count{method="GET",'
        'path="/api/v1/health"} 1'
    ) in body
    assert (
        'tree_http_request_duration_seconds_sum{method="GET",'
        'path="/api/v1/health"}'
    ) in body
    assert 'tree_http_request_duration_seconds_bucket{le="0.005",' in body
    # /metrics is excluded from its own metrics to avoid scrape feedback.
    assert 'path="/metrics"' not in body
    assert "/metrics" not in app.openapi()["paths"]


async def test_metrics_endpoint_returns_404_problem_when_disabled() -> None:
    app = _app(metrics_enabled=False)
    assert app.state.metrics is None

    response = await get(app, "/metrics")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith(
        "application/problem+json"
    )
    assert response.json()["title"] == "Not Found"
    assert response.json()["status"] == 404
    assert "/metrics" not in app.openapi()["paths"]


async def test_metrics_records_422_404_and_500() -> None:
    app = _app()

    @app.post("/api/v1/_validate")
    async def validate(payload: _Payload) -> dict[str, int]:
        return {"age": payload.age}

    @app.get("/api/v1/_boom")
    async def boom() -> None:
        raise RuntimeError("boom")

    invalid = await post(app, "/api/v1/_validate", json={"age": "bad"})
    missing = await get(app, "/api/v1/nope")
    exploded = await get(app, "/api/v1/_boom")
    body = (await get(app, "/metrics")).text

    assert invalid.status_code == 422
    assert missing.status_code == 404
    assert exploded.status_code == 500
    assert (
        'tree_http_requests_total{method="POST",'
        'path="/api/v1/_validate",status="422"} 1'
    ) in body
    assert (
        'tree_http_requests_total{method="GET",'
        'path="/api/v1/nope",status="404"} 1'
    ) in body
    assert (
        'tree_http_requests_total{method="GET",'
        'path="/api/v1/_boom",status="500"} 1'
    ) in body


async def test_metrics_middleware_records_500_when_exception_propagates() -> None:
    middleware = MetricsMiddleware(app=None)  # type: ignore[arg-type]
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/explode",
            "headers": [],
            "query_string": b"",
            "scheme": "http",
            "server": ("testserver", 80),
        }
    )

    async def raise_error(request: Request) -> None:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        await middleware.dispatch(request, raise_error)

    assert (
        'tree_http_requests_total{method="GET",path="/explode",'
        'status="500"} 1'
    ) in render_metrics()


def test_outbox_and_ai_metric_helpers() -> None:
    record_outbox_event_processed(2)
    set_outbox_pending_events(7)
    record_ai_query(3)
    text = render_metrics()

    assert "tree_outbox_events_processed_total 2" in text
    assert "tree_outbox_pending_events 7" in text
    assert "tree_ai_queries_total 3" in text


async def test_metrics_work_with_async_client_and_ignore_metrics_scrape() -> None:
    app = _app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        await client.get("/api/v1/health")
        first = await client.get("/metrics")
        second = await client.get("/metrics")

    assert first.status_code == 200
    assert second.status_code == 200
    assert (
        'tree_http_requests_total{method="GET",'
        'path="/api/v1/health",status="200"} 1'
    ) in second.text
    assert 'path="/metrics"' not in second.text
