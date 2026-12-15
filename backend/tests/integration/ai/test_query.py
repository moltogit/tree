"""Integration tests: outbox -> pgvector -> Graph-RAG SSE endpoint."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid4

import httpx

from tree_app.application.services.readiness import ReadinessService
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.wiring import DatabaseResources
from tree_app.infrastructure.http import create_app


def _parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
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


async def _stream_query(
    client: httpx.AsyncClient,
    tree_id: str,
    payload: dict[str, object],
) -> tuple[httpx.Response, list[tuple[str, dict[str, Any]]]]:
    async with client.stream(
        "POST",
        f"/api/v1/trees/{tree_id}/ai/query",
        json=payload,
        headers={"Accept": "text/event-stream"},
    ) as response:
        raw = (await response.aread()).decode("utf-8")
        return response, _parse_sse(raw)


def _answer(events: list[tuple[str, dict[str, Any]]]) -> str:
    return "".join(
        str(data.get("text", "")) for name, data in events if name == "token"
    )


async def test_ai_query_streams_indexed_notes_and_reflects_outbox_updates(
    db: DatabaseResources, database_url: str
) -> None:
    settings = Settings(
        _env_file=None,
        env="test",
        database_url=database_url,
        llm_provider="deterministic",
        embedding_provider="deterministic",
        outbox_inline_relay=False,
    )
    app = create_app(settings=settings, readiness_service=ReadinessService([]))
    resources = app.state.database_resources
    assert resources is not None
    assert isinstance(resources, DatabaseResources)
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            created = await client.post(
                "/api/v1/trees", json={"name": "Familia RAG"}
            )
            assert created.status_code == 201
            tree_id = created.json()["tree"]["id"]
            root_id = created.json()["root_person"]["id"]

            patched = await client.patch(
                f"/api/v1/persons/{root_id}",
                json={
                    "display_name": "Ana García",
                    "notes": "Nota paleontología jurásica en Rosario.",
                },
            )
            assert patched.status_code == 200

            child = await client.post(
                f"/api/v1/trees/{tree_id}/persons/quick",
                json={
                    "display_name": "Beto García",
                    "relative_to_person_id": root_id,
                    "relation_kind": "child",
                },
            )
            assert child.status_code == 201
            beto_id = child.json()["person"]["id"]

            assert await resources.outbox_processor.process_pending() >= 1

            response, events = await _stream_query(
                client,
                tree_id,
                {"question": "¿Qué notas hay sobre paleontología jurásica?"},
            )
            assert response.status_code == 200
            assert response.headers["content-type"].startswith(
                "text/event-stream"
            )
            assert response.headers["cache-control"] == "no-cache"
            names = [name for name, _ in events]
            assert "token" in names
            assert "citation" in names
            assert names[-1] == "done"
            streamed = _answer(events)
            assert "paleontología jurásica" in streamed
            citations = [data for name, data in events if name == "citation"]
            assert any(item["person_id"] == root_id for item in citations)
            root_citation = next(
                item for item in citations if item["person_id"] == root_id
            )
            assert root_citation["label"] == "Ana García"
            assert root_citation["source_id"] is None
            done = events[-1][1]
            assert done["answer"] == streamed
            assert done["citations"] == citations

            # Inline note edit -> outbox -> reindex -> new answer reflects it.
            edited = await client.patch(
                f"/api/v1/persons/{root_id}",
                json={"notes": "Nueva nota sobre astronomía estelar."},
            )
            assert edited.status_code == 200
            assert await resources.outbox_processor.process_pending() >= 1

            _, edited_events = await _stream_query(
                client,
                tree_id,
                {"question": "¿Qué dice la nota sobre astronomía estelar?"},
            )
            edited_answer = _answer(edited_events)
            assert "astronomía estelar" in edited_answer
            assert "paleontología jurásica" not in edited_answer

            # Unrelated query must not invent or cite anything.
            _, unrelated_events = await _stream_query(
                client,
                tree_id,
                {"question": "fotosíntesis clorofila"},
            )
            assert _answer(unrelated_events) == (
                "No encontré información en el árbol para esa pregunta."
            )
            assert all(
                name != "citation" for name, _ in unrelated_events
            )
            assert unrelated_events[-1] == (
                "done",
                {
                    "answer": (
                        "No encontré información en el árbol para esa pregunta."
                    ),
                    "citations": [],
                },
            )

            # Focus person is prioritized and cited.
            _, focus_events = await _stream_query(
                client,
                tree_id,
                {
                    "question": "Contame sobre esta persona",
                    "person_id": beto_id,
                },
            )
            focus_citations = [
                data for name, data in focus_events if name == "citation"
            ]
            assert any(
                item["person_id"] == beto_id for item in focus_citations
            )

            # Validation: 404 tree, 422 question, 404 focus unknown.
            missing = await client.post(
                f"/api/v1/trees/{uuid4()}/ai/query",
                json={"question": "Hola"},
            )
            assert missing.status_code == 404
            assert missing.headers["content-type"].startswith(
                "application/problem+json"
            )
            assert missing.json()["code"] == "not_found"

            invalid = await client.post(
                f"/api/v1/trees/{tree_id}/ai/query",
                json={"question": "   "},
            )
            assert invalid.status_code == 422
            assert invalid.headers["content-type"].startswith(
                "application/problem+json"
            )
            assert invalid.json()["code"] == "validation_error"

            too_long = await client.post(
                f"/api/v1/trees/{tree_id}/ai/query",
                json={"question": "x" * 1001},
            )
            assert too_long.status_code == 422

            missing_focus = await client.post(
                f"/api/v1/trees/{tree_id}/ai/query",
                json={"question": "Hola", "person_id": str(uuid4())},
            )
            assert missing_focus.status_code == 404
            assert (
                missing_focus.headers["content-type"].startswith(
                    "application/problem+json"
                )
            )

            # Second tree data must not leak into the first tree's answers.
            other_tree = await client.post(
                "/api/v1/trees", json={"name": "Árbol secreto"}
            )
            other_tree_id = other_tree.json()["tree"]["id"]
            other_person_id = other_tree.json()["root_person"]["id"]
            await client.patch(
                f"/api/v1/persons/{other_person_id}",
                json={
                    "display_name": "Secreto Oculto",
                    "notes": "secreto árbol b confidencial",
                },
            )
            assert await resources.outbox_processor.process_pending() >= 1

            _, leak_events = await _stream_query(
                client,
                tree_id,
                {"question": "secreto árbol b confidencial"},
            )
            leak_text = _answer(leak_events)
            assert "Secreto Oculto" not in leak_text
            assert "confidencial" not in leak_text.lower()
            tree_persons = {
                root_id,
                beto_id,
            }
            for name, data in leak_events:
                if name == "citation":
                    assert data["person_id"] in tree_persons

            # Focus person from another tree is rejected as not found.
            cross_focus = await client.post(
                f"/api/v1/trees/{tree_id}/ai/query",
                json={
                    "question": "¿Quién es?",
                    "person_id": other_person_id,
                },
            )
            assert cross_focus.status_code == 404
            assert cross_focus.headers["content-type"].startswith(
                "application/problem+json"
            )

            # Cross-tree query still works on its own tree.
            _, other_events = await _stream_query(
                client,
                other_tree_id,
                {"question": "secreto árbol b confidencial"},
            )
            other_answer = _answer(other_events)
            assert "confidencial" in other_answer
            other_person_uuid = UUID(other_person_id)
            other_citations = [
                data for name, data in other_events if name == "citation"
            ]
            assert any(
                item["person_id"] == str(other_person_uuid)
                for item in other_citations
            )
    finally:
        await resources.dispose()
