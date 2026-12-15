"""Prometheus metrics endpoint at the application root (outside the API prefix)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import Response

from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http.errors import problem_response
from tree_app.infrastructure.observability.metrics import (
    METRICS_CONTENT_TYPE,
    render_metrics,
)

router = APIRouter(tags=["observability"])


@router.get(
    "/metrics",
    include_in_schema=False,
    summary="Prometheus metrics exposition",
)
async def get_metrics(request: Request) -> Response:
    settings: Settings = request.app.state.settings
    if not settings.metrics_enabled:
        return problem_response(
            status_code=404,
            title="Not Found",
            detail="Metrics are disabled",
            instance=request.url.path,
        )
    return Response(
        content=render_metrics(),
        media_type=METRICS_CONTENT_TYPE,
    )
