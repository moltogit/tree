"""Thread-safe Prometheus metrics with stdlib exposition format 0.0.4.

The implementation intentionally avoids extra dependencies: counters, gauges and
histograms are tiny in-memory structures guarded by a re-entrant lock and
rendered in the Prometheus text exposition format. It is suitable for a single
process (the standard uvicorn deployment model) and keeps metric cardinality
bounded by using route templates instead of raw paths.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterable
from typing import Any, Final

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from tree_app import __version__

METRICS_CONTENT_TYPE: Final = "text/plain; version=0.0.4; charset=utf-8"
PROMETHEUS_CONTENT_TYPE: Final = METRICS_CONTENT_TYPE

HISTOGRAM_BUCKETS: Final[tuple[float, ...]] = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
    10.0,
)
_BUCKET_LABELS: Final[tuple[str, ...]] = (
    "0.005",
    "0.01",
    "0.025",
    "0.05",
    "0.1",
    "0.25",
    "0.5",
    "1",
    "2.5",
    "5",
    "10",
)
_KNOWN_METHODS: Final[frozenset[str]] = frozenset(
    {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "CONNECT", "TRACE"}
)
_EXCLUDED_PATHS: Final[frozenset[str]] = frozenset({"/metrics"})


def normalize_method(method: str | None) -> str:
    """Normalize HTTP methods and collapse unknown ones into ``OTHER``."""
    if not method:
        return "OTHER"
    normalized = method.strip().upper()
    if not normalized:
        return "OTHER"
    return normalized if normalized in _KNOWN_METHODS else "OTHER"


def _normalize_path(path: str | None) -> str:
    if not path:
        return "/"
    return path


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _format_labels(labels: Iterable[tuple[str, str]]) -> str:
    rendered = [
        f'{name}="{_escape_label(value)}"' for name, value in labels
    ]
    if not rendered:
        return ""
    return "{" + ",".join(rendered) + "}"


def _format_float(value: float) -> str:
    if value == 0:
        return "0"
    return format(value, ".9g")


class _Histogram:
    """Cumulative histogram counts for one ``(method, path)`` series."""

    __slots__ = ("buckets", "count", "total")

    def __init__(self) -> None:
        self.buckets: list[int] = [0] * len(HISTOGRAM_BUCKETS)
        self.count: int = 0
        self.total: float = 0.0

    def observe(self, value: float) -> None:
        duration = max(0.0, float(value))
        self.count += 1
        self.total += duration
        for index, upper in enumerate(HISTOGRAM_BUCKETS):
            if duration <= upper:
                self.buckets[index] += 1
                break


class MetricsRegistry:
    """In-memory Prometheus registry for Tree API metrics."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._http_requests: dict[tuple[str, str, str], int] = {}
        self._http_durations: dict[tuple[str, str], _Histogram] = {}
        self._outbox_processed: int = 0
        self._outbox_pending: int = 0
        self._ai_queries: int = 0

    def reset(self) -> None:
        """Clear all collected samples (used by tests and manual resets)."""
        with self._lock:
            self._http_requests.clear()
            self._http_durations.clear()
            self._outbox_processed = 0
            self._outbox_pending = 0
            self._ai_queries = 0

    def record_http_request(
        self,
        method: str,
        path: str,
        status: int,
        duration_seconds: float,
    ) -> None:
        """Record one HTTP request counter sample and histogram observation."""
        normalized_method = normalize_method(method)
        normalized_path = _normalize_path(path)
        status_label = str(status)
        with self._lock:
            counter_key = (normalized_method, normalized_path, status_label)
            self._http_requests[counter_key] = (
                self._http_requests.get(counter_key, 0) + 1
            )
            histogram_key = (normalized_method, normalized_path)
            histogram = self._http_durations.get(histogram_key)
            if histogram is None:
                histogram = _Histogram()
                self._http_durations[histogram_key] = histogram
            histogram.observe(duration_seconds)

    def record_outbox_event_processed(self, count: int = 1) -> None:
        if count <= 0:
            return
        with self._lock:
            self._outbox_processed += count

    def set_outbox_pending_events(self, count: int) -> None:
        with self._lock:
            self._outbox_pending = max(0, int(count))

    def record_ai_query(self, count: int = 1) -> None:
        if count <= 0:
            return
        with self._lock:
            self._ai_queries += count

    def render(self) -> str:
        """Render all metrics in Prometheus text exposition format 0.0.4."""
        with self._lock:
            lines: list[str] = []

            lines.extend(
                [
                    "# HELP tree_build_info Build information for the Tree API.",
                    "# TYPE tree_build_info gauge",
                    f'tree_build_info{{version="{_escape_label(__version__)}"}} 1',
                ]
            )

            lines.extend(
                [
                    "# HELP tree_http_requests_total Total HTTP requests handled.",
                    "# TYPE tree_http_requests_total counter",
                ]
            )
            for method, path, status in sorted(self._http_requests):
                value = self._http_requests[(method, path, status)]
                labels = _format_labels(
                    (("method", method), ("path", path), ("status", status))
                )
                lines.append(f"tree_http_requests_total{labels} {value}")

            lines.extend(
                [
                    "# HELP tree_http_request_duration_seconds "
                    "HTTP request duration in seconds.",
                    "# TYPE tree_http_request_duration_seconds histogram",
                ]
            )
            for method, path in sorted(self._http_durations):
                histogram = self._http_durations[(method, path)]
                cumulative = 0
                for index, label in enumerate(_BUCKET_LABELS):
                    cumulative += histogram.buckets[index]
                    labels = _format_labels(
                        (("le", label), ("method", method), ("path", path))
                    )
                    lines.append(
                        "tree_http_request_duration_seconds_bucket"
                        f"{labels} {cumulative}"
                    )
                inf_labels = _format_labels(
                    (("le", "+Inf"), ("method", method), ("path", path))
                )
                lines.append(
                    "tree_http_request_duration_seconds_bucket"
                    f"{inf_labels} {histogram.count}"
                )
                series_labels = _format_labels(
                    (("method", method), ("path", path))
                )
                lines.append(
                    f"tree_http_request_duration_seconds_sum{series_labels} "
                    f"{_format_float(histogram.total)}"
                )
                lines.append(
                    f"tree_http_request_duration_seconds_count{series_labels} "
                    f"{histogram.count}"
                )

            lines.extend(
                [
                    "# HELP tree_outbox_events_processed_total "
                    "Total outbox events processed successfully.",
                    "# TYPE tree_outbox_events_processed_total counter",
                    f"tree_outbox_events_processed_total {self._outbox_processed}",
                ]
            )
            lines.extend(
                [
                    "# HELP tree_outbox_pending_events "
                    "Pending outbox events awaiting processing.",
                    "# TYPE tree_outbox_pending_events gauge",
                    f"tree_outbox_pending_events {self._outbox_pending}",
                ]
            )
            lines.extend(
                [
                    "# HELP tree_ai_queries_total Total AI graph queries executed.",
                    "# TYPE tree_ai_queries_total counter",
                    f"tree_ai_queries_total {self._ai_queries}",
                ]
            )
            return "\n".join(lines) + "\n"


METRICS: Final[MetricsRegistry] = MetricsRegistry()


def record_http_request(
    method: str,
    path: str,
    status: int,
    duration_seconds: float,
) -> None:
    """Record an HTTP request in the global registry."""
    METRICS.record_http_request(method, path, status, duration_seconds)


def record_outbox_event_processed(count: int = 1) -> None:
    """Increment the outbox processed counter in the global registry."""
    METRICS.record_outbox_event_processed(count)


def set_outbox_pending_events(count: int) -> None:
    """Update the pending outbox events gauge in the global registry."""
    METRICS.set_outbox_pending_events(count)


def record_ai_query(count: int = 1) -> None:
    """Increment the AI queries counter in the global registry."""
    METRICS.record_ai_query(count)


def render_metrics() -> str:
    """Render the global registry in Prometheus text format."""
    return METRICS.render()


def reset_metrics() -> None:
    """Reset the global registry."""
    METRICS.reset()


def _route_label(request: Request) -> str:
    """Resolve the low-cardinality route template for a request."""
    fastapi_scope: Any = request.scope.get("fastapi")
    if isinstance(fastapi_scope, dict):
        context: Any = fastapi_scope.get("effective_route_context")
        path_format = getattr(context, "path_format", None)
        if isinstance(path_format, str) and path_format:
            return path_format
    route: Any = request.scope.get("route")
    if route is not None:
        route_path = getattr(route, "path", None)
        if isinstance(route_path, str) and route_path:
            return route_path
    return request.url.path


class MetricsMiddleware(BaseHTTPMiddleware):
    """Measure request duration and record Prometheus metrics for each request.

    ``/metrics`` is excluded so scraping does not feed back into the metrics.
    Any exception propagating through the middleware is recorded as status 500
    and re-raised (the application exception handlers normally convert it into
    a ProblemDetails 500 response before reaching this point).
    """

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        path = request.url.path
        if path in _EXCLUDED_PATHS:
            return await call_next(request)
        started_at = time.perf_counter()
        method = request.method
        try:
            response = await call_next(request)
        except Exception:
            duration = time.perf_counter() - started_at
            record_http_request(method, _route_label(request), 500, duration)
            raise
        duration = time.perf_counter() - started_at
        record_http_request(
            method,
            _route_label(request),
            response.status_code,
            duration,
        )
        return response


__all__ = [
    "HISTOGRAM_BUCKETS",
    "METRICS",
    "METRICS_CONTENT_TYPE",
    "PROMETHEUS_CONTENT_TYPE",
    "MetricsMiddleware",
    "MetricsRegistry",
    "normalize_method",
    "record_ai_query",
    "record_http_request",
    "record_outbox_event_processed",
    "render_metrics",
    "reset_metrics",
    "set_outbox_pending_events",
]
