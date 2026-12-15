"""Tests for optional OpenTelemetry tracing and trace-aware logging."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from typing import Any

import pytest
import structlog
from fastapi import FastAPI

from tests.fakes import get
from tree_app.application.services.readiness import ReadinessService
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http import create_app
from tree_app.infrastructure.logging import configure_logging
from tree_app.infrastructure.observability import tracing
from tree_app.infrastructure.observability.tracing import (
    current_trace_id,
    setup_tracing,
    shutdown_tracing,
)


@pytest.fixture(autouse=True)
def _fresh_logging() -> Iterator[None]:
    configure_logging(Settings(_env_file=None, log_json=True))
    yield


def _json_lines(output: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in output.splitlines():
        stripped = line.strip()
        if stripped.startswith("{"):
            events.append(json.loads(stripped))
    return events


def test_setup_tracing_disabled_is_noop() -> None:
    app = FastAPI()
    settings = Settings(_env_file=None, otel_enabled=False)
    assert setup_tracing(app, settings) is None
    shutdown_tracing()


def test_traces_endpoint_normalization() -> None:
    assert (
        tracing._traces_endpoint("http://collector:4318")
        == "http://collector:4318/v1/traces"
    )
    assert (
        tracing._traces_endpoint("http://collector:4318/")
        == "http://collector:4318/v1/traces"
    )
    assert (
        tracing._traces_endpoint("http://collector:4318/v1/traces")
        == "http://collector:4318/v1/traces"
    )
    assert (
        tracing._traces_endpoint("  ")
        == "http://localhost:4318/v1/traces"
    )


async def test_create_app_otel_enabled_degrades_when_sdk_missing(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    for module_name in (
        "opentelemetry.exporter.otlp.proto.http.trace_exporter",
        "opentelemetry.instrumentation.fastapi",
        "opentelemetry.sdk.resources",
        "opentelemetry.sdk.trace",
        "opentelemetry.sdk.trace.export",
    ):
        monkeypatch.setitem(sys.modules, module_name, None)  # type: ignore[arg-type]

    app = create_app(
        settings=Settings(
            _env_file=None,
            database_url="",
            redis_url="",
            rate_limit_per_minute=0,
            otel_enabled=True,
            otel_endpoint="http://collector:4318",
        ),
        readiness_service=ReadinessService([]),
    )
    response = await get(app, "/api/v1/health")
    async with app.router.lifespan_context(app):
        pass

    assert response.status_code == 200
    assert app.state.tracer_provider is None
    output = capsys.readouterr().out
    events = _json_lines(output)
    assert any(
        event.get("event") == "otel_dependencies_missing"
        for event in events
    )


def test_setup_tracing_wires_provider_exporter_and_instrumentor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: dict[str, Any] = {}

    class FakeResource:
        @classmethod
        def create(cls, attributes: dict[str, str]) -> object:
            created["resource"] = attributes
            return attributes

    class FakeProvider:
        def __init__(self, resource: object) -> None:
            created["provider"] = self
            self.resource = resource
            self.processors: list[object] = []
            self.shutdown_called = False

        def add_span_processor(self, processor: object) -> None:
            self.processors.append(processor)

        def shutdown(self) -> None:
            self.shutdown_called = True

    class FakeExporter:
        def __init__(self, *, endpoint: str) -> None:
            created["endpoint"] = endpoint

    class FakeBatchProcessor:
        def __init__(self, exporter: object) -> None:
            created["exporter"] = exporter

    class FakeTrace:
        @staticmethod
        def set_tracer_provider(provider: object) -> None:
            created["global_provider"] = provider

    class FakeInstrumentor:
        @staticmethod
        def instrument_app(app: object, *, tracer_provider: object) -> None:
            created["instrumented"] = (app, tracer_provider)

    components = tracing._OtelComponents(
        trace=FakeTrace,
        tracer_provider_cls=FakeProvider,
        resource_cls=FakeResource,
        batch_span_processor_cls=FakeBatchProcessor,
        otlp_span_exporter_cls=FakeExporter,
        fastapi_instrumentor_cls=FakeInstrumentor,
    )
    monkeypatch.setattr(
        tracing, "_load_otel_components", lambda: components
    )
    app = FastAPI()
    settings = Settings(
        _env_file=None,
        otel_enabled=True,
        otel_endpoint="http://collector:4318",
    )

    provider = setup_tracing(app, settings)

    assert provider is created["provider"]
    assert created["resource"]["service.name"] == "tree-api"
    assert created["endpoint"] == "http://collector:4318/v1/traces"
    assert created["exporter"] is not None
    assert created["global_provider"] is provider
    assert created["instrumented"] == (app, provider)
    assert app.state.tracer_provider is provider
    assert created["provider"].processors

    shutdown_tracing()
    assert created["provider"].shutdown_called is True
    # Calling shutdown twice is safe.
    shutdown_tracing()


def test_setup_tracing_creation_error_degrades(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    class BrokenProvider:
        def __init__(self, *, resource: object) -> None:
            raise RuntimeError("bad otel config")

    class FakeResource:
        @classmethod
        def create(cls, attributes: dict[str, str]) -> object:
            return attributes

    class Unused:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

    components = tracing._OtelComponents(
        trace=Unused(),
        tracer_provider_cls=BrokenProvider,
        resource_cls=FakeResource,
        batch_span_processor_cls=Unused,
        otlp_span_exporter_cls=Unused,
        fastapi_instrumentor_cls=Unused,
    )
    monkeypatch.setattr(
        tracing, "_load_otel_components", lambda: components
    )
    app = FastAPI()
    settings = Settings(_env_file=None, otel_enabled=True)
    configure_logging(Settings(_env_file=None, log_json=True))

    assert setup_tracing(app, settings) is None
    events = _json_lines(capsys.readouterr().out)
    assert any(event.get("event") == "otel_setup_failed" for event in events)


def test_current_trace_id_and_logging_context(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    import opentelemetry.trace as otel_trace

    class FakeSpanContext:
        is_valid = True
        trace_id = 0x1234567890ABCDEF1234567890ABCDEF

    class FakeSpan:
        def get_span_context(self) -> FakeSpanContext:
            return FakeSpanContext()

    monkeypatch.setattr(
        otel_trace, "get_current_span", lambda: FakeSpan()
    )
    assert current_trace_id() == "1234567890abcdef1234567890abcdef"

    configure_logging(Settings(_env_file=None, log_json=True))
    logger = structlog.get_logger("tree_app.test.tracing")
    with structlog.contextvars.bound_contextvars(
        correlation_id="corr-1", tree_id="tree-1"
    ):
        logger.info("event_with_trace")
    events = _json_lines(capsys.readouterr().out)
    event = next(
        item for item in events if item.get("event") == "event_with_trace"
    )
    assert event["trace_id"] == "1234567890abcdef1234567890abcdef"
    assert event["correlation_id"] == "corr-1"
    assert event["tree_id"] == "tree-1"


def test_current_trace_id_returns_none_without_valid_span(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import opentelemetry.trace as otel_trace

    class InvalidContext:
        is_valid = False
        trace_id = 0

    class InvalidSpan:
        def get_span_context(self) -> InvalidContext:
            return InvalidContext()

    monkeypatch.setattr(
        otel_trace, "get_current_span", lambda: InvalidSpan()
    )
    assert current_trace_id() is None
