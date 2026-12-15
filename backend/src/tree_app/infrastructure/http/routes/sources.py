"""Source citation endpoints: create, list and delete documentary sources."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request

from tree_app.infrastructure.http.converters import source_citation_to_schema
from tree_app.infrastructure.http.dependencies import get_source_service
from tree_app.infrastructure.http.schemas import (
    CreateSourceCitationRequest,
    DeleteSourceResponse,
    SourceCitation,
    SourceCitationListResponse,
)

router = APIRouter(tags=["sources"])


@router.get(
    "/trees/{tree_id}/sources",
    response_model=SourceCitationListResponse,
    summary="Listar fuentes legales (filtro opcional person_id)",
    operation_id="listSourceCitations",
)
async def list_source_citations(
    request: Request,
    tree_id: UUID,
    person_id: Annotated[UUID | None, Query()] = None,
) -> SourceCitationListResponse:
    service = get_source_service(request)
    sources = await service.list_sources(tree_id, person_id=person_id)
    return SourceCitationListResponse(
        sources=[source_citation_to_schema(source) for source in sources]
    )


@router.post(
    "/trees/{tree_id}/sources",
    response_model=SourceCitation,
    status_code=201,
    summary="Adjuntar fuente legal/documento a persona",
    operation_id="createSourceCitation",
)
async def create_source_citation(
    request: Request,
    tree_id: UUID,
    payload: CreateSourceCitationRequest,
) -> SourceCitation:
    service = get_source_service(request)
    source = await service.create_source(
        tree_id,
        title=payload.title,
        person_id=payload.person_id,
        media_object_id=payload.media_object_id,
        url=payload.url,
        citation_text=payload.citation_text,
    )
    return source_citation_to_schema(source)


@router.delete(
    "/sources/{source_id}",
    response_model=DeleteSourceResponse,
    summary="Eliminar fuente legal",
    operation_id="deleteSourceCitation",
)
async def delete_source_citation(
    request: Request, source_id: UUID
) -> DeleteSourceResponse:
    service = get_source_service(request)
    deleted_id = await service.delete_source(source_id)
    return DeleteSourceResponse(deleted_source_id=deleted_id)
