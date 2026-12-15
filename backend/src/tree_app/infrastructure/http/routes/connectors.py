"""External genealogy connector endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request

from tree_app.infrastructure.http.converters import external_search_result_to_schema
from tree_app.infrastructure.http.dependencies import get_external_service
from tree_app.infrastructure.http.schemas import ExternalSearchResponse

router = APIRouter(tags=["connectors"])


@router.get(
    "/trees/{tree_id}/connectors/external/search",
    response_model=ExternalSearchResponse,
    summary="Buscar personas en conector genealógico externo (ACL/sandbox)",
    operation_id="searchExternalConnector",
)
async def search_external_connector(
    request: Request,
    tree_id: UUID,
    query: Annotated[str, Query(min_length=1, max_length=200)],
    provider: Annotated[str, Query()] = "sandbox",
) -> ExternalSearchResponse:
    service = get_external_service(request)
    result = await service.search(
        tree_id, query, provider=provider
    )
    return external_search_result_to_schema(result)
