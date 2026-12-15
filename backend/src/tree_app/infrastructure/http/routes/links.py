"""Link endpoints: create and delete relationships."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, Request

from tree_app.infrastructure.http.converters import link_to_schema, union_to_schema
from tree_app.infrastructure.http.dependencies import get_tree_service
from tree_app.infrastructure.http.schemas import (
    CreateLinkRequest,
    CreateLinkResponse,
    DeleteLinkResponse,
)

router = APIRouter(tags=["links"])


@router.post(
    "/trees/{tree_id}/links",
    response_model=CreateLinkResponse,
    status_code=201,
    summary="Unir dos personas existentes (pareja o filiación padre/madre→hijo/a)",
    operation_id="createLink",
)
async def create_link(
    request: Request,
    tree_id: UUID,
    payload: CreateLinkRequest,
) -> CreateLinkResponse:
    service = get_tree_service(request)
    result = await service.create_link(
        tree_id,
        kind=payload.kind.value,
        person_id=payload.person_id,
        other_person_id=payload.other_person_id,
    )
    return CreateLinkResponse(
        link=link_to_schema(result.link),
        union=(
            union_to_schema(result.union) if result.union is not None else None
        ),
        undo_token=result.undo_token,
    )


@router.delete(
    "/trees/{tree_id}/links/{link_id}",
    response_model=DeleteLinkResponse,
    summary="Desvincular relación sin borrar personas",
    operation_id="deleteLink",
)
async def delete_link(
    request: Request,
    tree_id: UUID,
    link_id: Annotated[str, Path(min_length=1, max_length=512)],
) -> DeleteLinkResponse:
    service = get_tree_service(request)
    result = await service.delete_link(tree_id, link_id)
    return DeleteLinkResponse(
        deleted_link_id=result.deleted_link_id,
        undo_token=result.undo_token,
    )
