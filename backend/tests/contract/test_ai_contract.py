"""HTTP contract tests for the Graph-RAG SSE endpoint (W3-M2)."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI

from tests.contract.conftest import (
    FakeAiQueryService,
    FakeTreeService,
    StaticChecker,
)
from tests.contract.http_helpers import post
from tree_app.application.ai.query_service import AiQueryService
from tree_app.application.ports.llm import (
    LLMUnavailableError,
    ProviderConfigurationError,
)
from tree_app.application.ports.vector import VectorSearchResult
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain import NotFoundError
from tree_app.domain.value_objects.readiness import CheckState
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http import create_app


def parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                event_name = line[len("event:") :].strip()
            elif line.startswith("data:"):
                data_lines.append(line[len("data:") :].strip())
        if data_lines:
            events.append((event_name, json.loads("\n".join(data_lines))))
    return events


def _assert_problem(
    response: Any,
    *,
    status: int,
    title: str,
    code: str,
) -> dict[str, Any]:
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["title"] == title
    assert body["status"] == status
    assert body["code"] == code
    return body


async def test_ai_operation_metadata_matches_contract(
    app: FastAPI, contract_doc: dict[str, Any]
) -> None:
    path = "/api/v1/trees/{tree_id}/ai/query"
    operation = app.openapi()["paths"][path]["post"]
    assert operation["operationId"] == "queryAi"
    assert operation.get("tags") == ["ai"]
    assert "text/event-stream" in operation["responses"]["200"]["content"]
    contract_operation = contract_doc["paths"][
        "/trees/{tree_id}/ai/query"
    ]["post"]
    assert contract_operation["operationId"] == "queryAi"
    assert contract_operation["tags"] == ["ai"]


async def test_ai_query_streams_tokens_citation_and_done(
    app: FastAPI, fake_ai_service: FakeAiQueryService
) -> None:
    tree_id = (await post(app, "/api/v1/trees", json={})).json()["tree"]["id"]
    person_id = str(uuid4())

    response = await post(
        app,
        f"/api/v1/trees/{tree_id}/ai/query",
        json={"question": "¿Quién es Ana?", "person_id": person_id},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
    events = parse_sse(response.text)
    assert [name for name, _ in events] == [
        "token",
        "token",
        "citation",
        "done",
    ]
    assert "".join(
        event["text"] for name, event in events if name == "token"
    ) == "Respuesta del árbol."
    citation = events[2][1]
    assert set(citation) == {"person_id", "source_id", "label"}
    done = events[3][1]
    assert done["answer"] == "Respuesta del árbol."
    assert done["citations"] == [citation]

    validate_call = fake_ai_service.calls[0]
    assert validate_call == (
        "validate_query",
        {
            "tree_id": UUID(tree_id),
            "question": "¿Quién es Ana?",
            "person_id": UUID(person_id),
        },
    )
    stream_call = fake_ai_service.calls[1]
    assert stream_call[0] == "stream_query"


async def test_ai_query_validation_errors_return_422(
    app: FastAPI,
) -> None:
    tree_id = (await post(app, "/api/v1/trees", json={})).json()["tree"]["id"]

    missing = await post(app, f"/api/v1/trees/{tree_id}/ai/query", json={})
    assert missing.status_code == 422
    assert missing.headers["content-type"].startswith(
        "application/problem+json"
    )

    empty = await post(
        app, f"/api/v1/trees/{tree_id}/ai/query", json={"question": ""}
    )
    assert empty.status_code == 422

    too_long = await post(
        app,
        f"/api/v1/trees/{tree_id}/ai/query",
        json={"question": "x" * 1001},
    )
    assert too_long.status_code == 422

    extra = await post(
        app,
        f"/api/v1/trees/{tree_id}/ai/query",
        json={"question": "Hola", "extra": True},
    )
    assert extra.status_code == 422

    whitespace = await post(
        app,
        f"/api/v1/trees/{tree_id}/ai/query",
        json={"question": "   "},
    )
    _assert_problem(
        whitespace,
        status=422,
        title="Unprocessable Entity",
        code="validation_error",
    )

    bad_person = await post(
        app,
        f"/api/v1/trees/{tree_id}/ai/query",
        json={"question": "Hola", "person_id": "not-a-uuid"},
    )
    assert bad_person.status_code == 422

    bad_tree = await post(
        app, "/api/v1/trees/not-a-uuid/ai/query", json={"question": "Hola"}
    )
    assert bad_tree.status_code == 422


async def test_ai_query_missing_tree_returns_404(
    app_factory: Any, fake_service: FakeTreeService
) -> None:
    app = app_factory()
    fake_service.errors["get_tree"] = NotFoundError("Tree not found")
    response = await post(
        app,
        f"/api/v1/trees/{uuid4()}/ai/query",
        json={"question": "¿Quién es Ana?"},
    )
    _assert_problem(
        response,
        status=404,
        title="Not Found",
        code="not_found",
    )


async def test_ai_provider_errors_map_to_503_and_stream_errors_to_sse(
    app_factory: Any, fake_ai_service: FakeAiQueryService
) -> None:
    app = app_factory()
    tree_id = (await post(app, "/api/v1/trees", json={})).json()["tree"]["id"]

    fake_ai_service.errors["validate_query"] = ProviderConfigurationError(
        "OpenAI API key is not configured"
    )
    configured = await post(
        app,
        f"/api/v1/trees/{tree_id}/ai/query",
        json={"question": "Hola"},
    )
    _assert_problem(
        configured,
        status=503,
        title="Service Unavailable",
        code="provider_unavailable",
    )

    fake_ai_service.errors["validate_query"] = LLMUnavailableError("LLM down")
    unavailable = await post(
        app,
        f"/api/v1/trees/{tree_id}/ai/query",
        json={"question": "Hola"},
    )
    _assert_problem(
        unavailable,
        status=503,
        title="Service Unavailable",
        code="llm_unavailable",
    )

    fake_ai_service.errors.clear()
    fake_ai_service.errors["stream_query"] = RuntimeError("stream broke")
    streamed = await post(
        app,
        f"/api/v1/trees/{tree_id}/ai/query",
        json={"question": "Hola"},
    )
    assert streamed.status_code == 200
    assert streamed.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(streamed.text)
    assert events == [("error", {"detail": "stream broke"})]


async def test_ai_query_without_configured_service_returns_503(
    fake_service: FakeTreeService,
) -> None:
    app = create_app(
        settings=Settings(_env_file=None, database_url=""),
        readiness_service=ReadinessService([StaticChecker("database", CheckState.OK)]),
        tree_service=fake_service,
    )
    assert app.state.ai_query_service is None
    response = await post(
        app,
        f"/api/v1/trees/{uuid4()}/ai/query",
        json={"question": "Hola"},
    )
    _assert_problem(
        response,
        status=503,
        title="Service Unavailable",
        code="provider_unavailable",
    )


async def test_ai_wiring_uses_resources_or_builds_injected_service(
    fake_service: FakeTreeService,
) -> None:
    default_app = create_app(
        settings=Settings(_env_file=None),
        readiness_service=ReadinessService([StaticChecker("database", CheckState.OK)]),
    )
    resources = default_app.state.database_resources
    assert resources is not None
    assert default_app.state.llm_provider is resources.llm_provider
    assert default_app.state.ai_query_service is resources.ai_query_service
    assert isinstance(resources.ai_query_service, AiQueryService)

    class _Store:
        async def search_similar(
            self,
            tree_id: UUID,
            query_embedding: list[float],
            limit: int = 5,
            min_score: float | None = None,
        ) -> list[VectorSearchResult]:
            return []

    built_app = create_app(
        settings=Settings(_env_file=None, database_url=""),
        readiness_service=ReadinessService([StaticChecker("database", CheckState.OK)]),
        tree_service=fake_service,
        vector_store=_Store(),  # type: ignore[arg-type]
    )
    assert isinstance(built_app.state.ai_query_service, AiQueryService)
    assert built_app.state.llm_provider is not None
