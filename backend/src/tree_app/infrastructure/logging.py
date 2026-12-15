"""Structured logging configuration with structlog to stdout."""

import logging
import sys
from typing import Any

import structlog

from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.observability.tracing import current_trace_id


def add_trace_id(
    logger: Any, method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Attach the active OpenTelemetry trace id to structured log events."""
    trace_id = current_trace_id()
    if trace_id is not None:
        event_dict.setdefault("trace_id", trace_id)
    return event_dict


def configure_logging(settings: Settings) -> None:
    """Configure structlog for JSON (or console in development) output to stdout."""
    level = logging.getLevelNamesMapping()[settings.log_level]
    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        add_trace_id,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]
    renderer: Any = (
        structlog.processors.JSONRenderer()
        if settings.log_json
        else structlog.dev.ConsoleRenderer()
    )
    structlog.configure(
        processors=[*shared_processors, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=False,
    )
