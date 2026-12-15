"""Graph-RAG query endpoint streaming Server-Sent Events (SSE)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from tree_app.infrastructure.http.dependencies import get_ai_query_service
from tree_app.infrastructure.http.schemas import AiQueryRequest
from tree_app.infrastructure.observability.metrics import record_ai_query

router = APIRouter(tags=["ai"])

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def format_sse_event(event: str, data: dict[str, object]) -> str:
    """Serialize one named SSE event exactly as consumed by the frontend."""
    encoded = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {encoded}\n\n"


@router.post(
    "/trees/{tree_id}/ai/query",
    operation_id="queryAi",
    summary="Preguntar al árbol en lenguaje natural (SSE con citas)",
    response_model=None,
    responses={
        200: {
            "description": "Flujo SSE",
            "content": {
                "text/event-stream": {
                    "schema": {"type": "string"},
                }
            },
        }
    },
)
async def query_ai(
    request: Request,
    tree_id: UUID,
    payload: AiQueryRequest,
) -> StreamingResponse:
    service = get_ai_query_service(request)
    await service.validate_query(tree_id, payload.question, payload.person_id)
    record_ai_query(1)

    async def event_stream() -> AsyncIterator[str]:
        try:
            async for event, data in service.stream_query(
                tree_id, payload.question, person_id=payload.person_id
            ):
                yield format_sse_event(event, data)
        except Exception as exc:
            detail = str(exc) or "La consulta al árbol falló"
            yield format_sse_event("error", {"detail": detail})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=dict(SSE_HEADERS),
    )
