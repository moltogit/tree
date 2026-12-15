"""Optional OpenTelemetry tracing integration.

OpenTelemetry is an optional runtime capability: when ``TREE_OTEL_ENABLED`` is
false this module does not import any OTel package. When it is true and the
OTel SDK/exporter packages are not installed, setup degrades to a no-op and
logs a warning without breaking application startup.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any

import structlog

from tree_app import __version__
from tree_app.infrastructure.config import Settings

logger = structlog.get_logger(__name__)

_service_version = __version__
_active_provider: Any | None = None


@dataclass(frozen=True, slots=True)
class _OtelComponents:
    """Lazy-imported OpenTelemetry classes used by :func:`setup_tracing`."""

    trace: Any
    tracer_provider_cls: Any
    resource_cls: Any
    batch_span_processor_cls: Any
    otlp_span_exporter_cls: Any
    fastapi_instrumentor_cls: Any


def _load_otel_components() -> _OtelComponents:
    """Import OTel SDK/exporter/instrumentation classes on demand."""
    trace = importlib.import_module("opentelemetry.trace")
    exporter_module = importlib.import_module(
        "opentelemetry.exporter.otlp.proto.http.trace_exporter"
    )
    instrumentation_module = importlib.import_module(
        "opentelemetry.instrumentation.fastapi"
    )
    resources_module = importlib.import_module("opentelemetry.sdk.resources")
    sdk_trace_module = importlib.import_module("opentelemetry.sdk.trace")
    export_module = importlib.import_module(
        "opentelemetry.sdk.trace.export"
    )

    return _OtelComponents(
        trace=trace,
        tracer_provider_cls=sdk_trace_module.TracerProvider,
        resource_cls=resources_module.Resource,
        batch_span_processor_cls=export_module.BatchSpanProcessor,
        otlp_span_exporter_cls=exporter_module.OTLPSpanExporter,
        fastapi_instrumentor_cls=instrumentation_module.FastAPIInstrumentor,
    )


def _traces_endpoint(endpoint: str) -> str:
    """Return the OTLP HTTP traces endpoint for a base collector URL."""
    cleaned = endpoint.strip() or "http://localhost:4318"
    if cleaned.endswith("/v1/traces"):
        return cleaned
    return cleaned.rstrip("/") + "/v1/traces"


def setup_tracing(app: Any, settings: Settings) -> Any | None:
    """Configure OTel tracing for ``app`` when enabled.

    Returns the tracer provider on success, or ``None`` when disabled or when
    the optional OTel packages are unavailable. Failures are logged and never
    prevent the API from starting.
    """
    if not settings.otel_enabled:
        return None

    try:
        components = _load_otel_components()
    except ImportError as exc:
        logger.warning("otel_dependencies_missing", error=str(exc))
        return None
    except Exception as exc:
        logger.warning("otel_setup_failed", error=str(exc))
        return None

    global _active_provider
    provider: Any | None = None
    try:
        resource = components.resource_cls.create(
            {
                "service.name": "tree-api",
                "service.version": _service_version,
            }
        )
        provider = components.tracer_provider_cls(resource=resource)
        exporter = components.otlp_span_exporter_cls(
            endpoint=_traces_endpoint(settings.otel_endpoint)
        )
        provider.add_span_processor(
            components.batch_span_processor_cls(exporter)
        )
        components.trace.set_tracer_provider(provider)
        components.fastapi_instrumentor_cls.instrument_app(
            app, tracer_provider=provider
        )
    except Exception as exc:
        logger.warning("otel_setup_failed", error=str(exc))
        if provider is not None:
            try:
                provider.shutdown()
            except Exception:
                logger.warning("otel_shutdown_failed", exc_info=True)
        return None

    _active_provider = provider
    if hasattr(app, "state"):
        app.state.tracer_provider = provider
    logger.info("otel_tracing_enabled", endpoint=settings.otel_endpoint)
    return provider


def shutdown_tracing(provider: Any | None = None) -> None:
    """Shut down the active tracer provider (no-op when tracing is disabled)."""
    global _active_provider
    target = provider if provider is not None else _active_provider
    _active_provider = None
    if target is None:
        return
    try:
        target.shutdown()
    except Exception:
        logger.warning("otel_shutdown_failed", exc_info=True)


def current_trace_id() -> str | None:
    """Return the active OTel trace id as 32 hex chars, or ``None``."""
    try:
        from opentelemetry import trace

        span = trace.get_current_span()
        context = span.get_span_context()
    except Exception:
        return None
    if not getattr(context, "is_valid", False):
        return None
    trace_id = getattr(context, "trace_id", 0)
    if not trace_id:
        return None
    try:
        return format(int(trace_id), "032x")
    except (TypeError, ValueError):
        return None


__all__ = ["current_trace_id", "setup_tracing", "shutdown_tracing"]
