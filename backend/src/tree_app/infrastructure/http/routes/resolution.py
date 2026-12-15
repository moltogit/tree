"""Semantic duplicate resolution endpoints (candidates and atomic merge)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request

from tree_app.infrastructure.http.converters import (
    merge_persons_response,
    resolution_candidates_response,
)
from tree_app.infrastructure.http.dependencies import (
    get_resolution_service,
    get_settings,
)
from tree_app.infrastructure.http.schemas import (
    MergePersonsRequest,
    MergePersonsResponse,
    ResolutionCandidatesResponse,
)

router = APIRouter(tags=["resolution"])


@router.get(
    "/trees/{tree_id}/resolution/candidates",
    response_model=ResolutionCandidatesResponse,
    summary="Listar candidatos de duplicados semánticos",
    operation_id="listResolutionCandidates",
)
async def list_resolution_candidates(
    request: Request,
    tree_id: UUID,
    threshold: Annotated[float, Query(ge=0.0, le=1.0)] = 0.75,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ResolutionCandidatesResponse:
    service = get_resolution_service(request)
    settings = get_settings(request)
    candidates = await service.list_candidates(
        tree_id, threshold=threshold, limit=limit
    )
    return resolution_candidates_response(candidates, settings)


@router.post(
    "/trees/{tree_id}/resolution/merge",
    response_model=MergePersonsResponse,
    summary="Fusionar dos personas duplicadas en 1 clic (atómico y reversible)",
    operation_id="mergePersons",
)
async def merge_persons(
    request: Request,
    tree_id: UUID,
    payload: MergePersonsRequest,
) -> MergePersonsResponse:
    service = get_resolution_service(request)
    settings = get_settings(request)
    result = await service.merge_persons(
        tree_id,
        payload.primary_person_id,
        payload.secondary_person_id,
        dry_run=payload.dry_run,
    )
    return merge_persons_response(result, settings)
