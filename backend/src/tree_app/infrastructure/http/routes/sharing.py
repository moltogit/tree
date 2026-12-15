"""Sharing endpoints: manage links and consume them publicly."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Request

from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http.converters import (
    create_link_response,
    delete_link_response,
    delete_person_response,
    point_from_schema,
    quick_create_response,
    share_link_to_schema,
    shared_tree_to_schema,
    undo_response,
    update_person_changes_from_schema,
    update_person_response,
)
from tree_app.infrastructure.http.dependencies import (
    get_settings,
    get_share_service,
)
from tree_app.infrastructure.http.schemas import (
    CreateLinkRequest,
    CreateLinkResponse,
    CreateShareLinkRequest,
    CreateShareLinkResponse,
    DeleteLinkResponse,
    DeletePersonResponse,
    QuickCreatePersonRequest,
    QuickCreatePersonResponse,
    SharedTreeResponse,
    ShareLink,
    ShareListResponse,
    UndoResponse,
    UpdatePersonRequest,
    UpdatePersonResponse,
)

router = APIRouter(tags=["sharing"])


@router.get(
    "/trees/{tree_id}/shares",
    response_model=ShareListResponse,
    summary="Listar enlaces compartidos del árbol",
    operation_id="listShareLinks",
)
async def list_share_links(
    request: Request, tree_id: UUID
) -> ShareListResponse:
    service = get_share_service(request)
    settings: Settings = get_settings(request)
    shares = await service.list_shares(tree_id)
    return ShareListResponse(
        shares=[share_link_to_schema(share, settings) for share in shares]
    )


@router.post(
    "/trees/{tree_id}/shares",
    response_model=CreateShareLinkResponse,
    status_code=201,
    summary="Crear enlace compartible en 1 llamada",
    operation_id="createShareLink",
)
async def create_share_link(
    request: Request,
    tree_id: UUID,
    payload: Annotated[CreateShareLinkRequest | None, Body()] = None,
) -> CreateShareLinkResponse:
    service = get_share_service(request)
    settings: Settings = get_settings(request)
    body = payload if payload is not None else CreateShareLinkRequest()
    share = await service.create_share(
        tree_id,
        role=body.role.value,
        redact_living=body.redact_living,
        expires_in_days=body.expires_in_days,
    )
    return CreateShareLinkResponse(share=share_link_to_schema(share, settings))


@router.delete(
    "/trees/{tree_id}/shares/{share_id}",
    response_model=ShareLink,
    summary="Revocar enlace compartido",
    operation_id="revokeShareLink",
)
async def revoke_share_link(
    request: Request, tree_id: UUID, share_id: UUID
) -> ShareLink:
    service = get_share_service(request)
    settings: Settings = get_settings(request)
    share = await service.revoke_share(tree_id, share_id)
    return share_link_to_schema(share, settings)


@router.get(
    "/share/{token}",
    response_model=SharedTreeResponse,
    summary="Obtener árbol compartido (público, con redacción de personas vivas)",
    operation_id="getSharedTree",
)
async def get_shared_tree(
    request: Request, token: str
) -> SharedTreeResponse:
    service = get_share_service(request)
    settings: Settings = get_settings(request)
    result = await service.get_shared_tree(token)
    return shared_tree_to_schema(result, settings)


@router.post(
    "/share/{token}/persons/quick",
    response_model=QuickCreatePersonResponse,
    status_code=201,
    summary="Crear persona vía enlace editor",
    operation_id="quickCreateSharedPerson",
)
async def quick_create_shared_person(
    request: Request,
    token: str,
    payload: QuickCreatePersonRequest,
) -> QuickCreatePersonResponse:
    service = get_share_service(request)
    settings: Settings = get_settings(request)
    result = await service.quick_create_shared_person(
        token,
        display_name=payload.display_name,
        position=point_from_schema(payload.position),
        relative_to_person_id=payload.relative_to_person_id,
        relation_kind=(
            payload.relation_kind.value if payload.relation_kind is not None else None
        ),
    )
    return quick_create_response(result, settings)


@router.patch(
    "/share/{token}/persons/{person_id}",
    response_model=UpdatePersonResponse,
    summary="Editar persona vía enlace editor",
    operation_id="updateSharedPerson",
)
async def update_shared_person(
    request: Request,
    token: str,
    person_id: UUID,
    payload: UpdatePersonRequest,
) -> UpdatePersonResponse:
    service = get_share_service(request)
    settings: Settings = get_settings(request)
    changes = update_person_changes_from_schema(payload)
    result = await service.update_shared_person(token, person_id, changes)
    return update_person_response(result, settings)


@router.delete(
    "/share/{token}/persons/{person_id}",
    response_model=DeletePersonResponse,
    summary="Eliminar persona vía enlace editor",
    operation_id="deleteSharedPerson",
)
async def delete_shared_person(
    request: Request, token: str, person_id: UUID
) -> DeletePersonResponse:
    service = get_share_service(request)
    result = await service.delete_shared_person(token, person_id)
    return delete_person_response(result)


@router.post(
    "/share/{token}/links",
    response_model=CreateLinkResponse,
    status_code=201,
    summary="Crear vínculo vía enlace editor",
    operation_id="createSharedLink",
)
async def create_shared_link(
    request: Request,
    token: str,
    payload: CreateLinkRequest,
) -> CreateLinkResponse:
    service = get_share_service(request)
    result = await service.create_shared_link(
        token,
        kind=payload.kind.value,
        person_id=payload.person_id,
        other_person_id=payload.other_person_id,
    )
    return create_link_response(result)


@router.delete(
    "/share/{token}/links/{link_id}",
    response_model=DeleteLinkResponse,
    summary="Desvincular vía enlace editor",
    operation_id="deleteSharedLink",
)
async def delete_shared_link(
    request: Request, token: str, link_id: str
) -> DeleteLinkResponse:
    service = get_share_service(request)
    result = await service.delete_shared_link(token, link_id)
    return delete_link_response(result)


@router.post(
    "/share/{token}/undo/{undo_token}",
    response_model=UndoResponse,
    summary="Deshacer vía enlace editor",
    operation_id="undoSharedOperation",
)
async def undo_shared_operation(
    request: Request, token: str, undo_token: str
) -> UndoResponse:
    service = get_share_service(request)
    result = await service.undo_shared_operation(token, undo_token)
    return undo_response(result)
