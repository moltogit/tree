import json
from typing import Any

import structlog

from tests.fakes import get
from tree_app.application.services.readiness import ReadinessService
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http import create_app
from tree_app.infrastructure.logging import configure_logging


def _json_lines(output: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in output.splitlines():
        stripped = line.strip()
        if stripped.startswith("{"):
            events.append(json.loads(stripped))
    return events


def _app() -> Any:
    return create_app(
        settings=Settings(_env_file=None, log_json=True),
        readiness_service=ReadinessService([]),
    )


async def test_propagates_correlation_id_and_tree_id(capsys: Any) -> None:
    app = _app()

    response = await get(
        app,
        "/api/v1/health",
        headers={"X-Correlation-ID": "corr-123", "X-Tree-ID": "tree-789"},
    )

    assert response.headers["X-Correlation-ID"] == "corr-123"
    events = _json_lines(capsys.readouterr().out)
    completed = [e for e in events if e.get("event") == "http_request_completed"]
    assert completed
    event = completed[-1]
    assert event["correlation_id"] == "corr-123"
    assert event["tree_id"] == "tree-789"
    assert event["status_code"] == 200
    assert event["path"] == "/api/v1/health"
    assert event["method"] == "GET"


async def test_generates_correlation_id_when_missing(capsys: Any) -> None:
    app = _app()

    response = await get(app, "/api/v1/health")

    correlation_id = response.headers["X-Correlation-ID"]
    assert len(correlation_id) == 32
    events = _json_lines(capsys.readouterr().out)
    started = [e for e in events if e.get("event") == "http_request_started"]
    assert started
    assert started[-1]["correlation_id"] == correlation_id
    assert "tree_id" not in started[-1]


def test_structured_log_json_with_context(capsys: Any) -> None:
    configure_logging(Settings(_env_file=None, log_json=True))
    logger = structlog.get_logger("tree_app.test")

    with structlog.contextvars.bound_contextvars(
        correlation_id="corr-1", tree_id="tree-1"
    ):
        logger.info("custom_event", answer=42)

    events = _json_lines(capsys.readouterr().out)
    assert len(events) == 1
    event = events[0]
    assert event["event"] == "custom_event"
    assert event["level"] == "info"
    assert event["answer"] == 42
    assert event["correlation_id"] == "corr-1"
    assert event["tree_id"] == "tree-1"
    assert "timestamp" in event


def test_log_level_filtering(capsys: Any) -> None:
    configure_logging(Settings(_env_file=None, log_json=True, log_level="WARNING"))
    logger = structlog.get_logger("tree_app.test")

    logger.info("should_not_appear")
    logger.warning("should_appear")

    output = capsys.readouterr().out
    assert "should_not_appear" not in output
    assert "should_appear" in output


def test_console_logging_when_json_disabled(capsys: Any) -> None:
    configure_logging(Settings(_env_file=None, log_json=False))
    logger = structlog.get_logger("tree_app.test")

    logger.info("console_event")

    output = capsys.readouterr().out
    assert "console_event" in output
    assert not output.strip().startswith("{")
