"""Analytics endpoints: kinship, chronological timeline and origins."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Request

from tree_app.infrastructure.http.converters import (
    kinship_response,
    origins_response,
    timeline_response,
)
from tree_app.infrastructure.http.dependencies import get_analytics_service
from tree_app.infrastructure.http.schemas import (
    KinshipResponse,
    OriginsResponse,
    TimelineResponse,
)

router = APIRouter(tags=["analytics"])


@router.get(
    "/trees/{tree_id}/analytics/kinship",
    response_model=KinshipResponse,
    summary="Calcular parentesco y camino mínimo entre dos personas",
    operation_id="getKinship",
)
async def get_kinship(
    request: Request,
    tree_id: UUID,
    person_a_id: UUID,
    person_b_id: UUID,
) -> KinshipResponse:
    service = get_analytics_service(request)
    result = await service.get_kinship(tree_id, person_a_id, person_b_id)
    return kinship_response(person_a_id, person_b_id, result)


@router.get(
    "/trees/{tree_id}/analytics/timeline",
    response_model=TimelineResponse,
    summary="Timeline cronológico del árbol",
    operation_id="getTimeline",
)
async def get_timeline(request: Request, tree_id: UUID) -> TimelineResponse:
    service = get_analytics_service(request)
    events = await service.get_timeline(tree_id)
    return timeline_response(events)


@router.get(
    "/trees/{tree_id}/analytics/origins",
    response_model=OriginsResponse,
    summary="Agregado geográfico de orígenes",
    operation_id="getOrigins",
)
async def get_origins(request: Request, tree_id: UUID) -> OriginsResponse:
    service = get_analytics_service(request)
    result = await service.get_origins(tree_id)
    return origins_response(result)
