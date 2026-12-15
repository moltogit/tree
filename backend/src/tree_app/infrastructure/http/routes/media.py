"""Media endpoints: presigned upload, completion, listing and binary download."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Query, Request, Response

from tree_app.domain.errors import ValidationError
from tree_app.domain.sources import sanitize_filename
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http.converters import (
    media_object_to_schema,
    media_upload_ticket_to_schema,
)
from tree_app.infrastructure.http.dependencies import (
    get_media_service,
    get_settings,
)
from tree_app.infrastructure.http.schemas import (
    CompleteMediaUploadRequest,
    MediaListResponse,
    MediaObject,
    MediaUploadRequest,
    MediaUploadTicket,
)

router = APIRouter(tags=["media"])


def _content_disposition(filename: str) -> str:
    try:
        safe = sanitize_filename(filename)
    except ValidationError:
        safe = "archivo"
    safe = safe.replace('"', "_")
    return f'inline; filename="{safe}"'


@router.post(
    "/trees/{tree_id}/media/uploads",
    response_model=MediaUploadTicket,
    status_code=201,
    summary="Crear ticket de subida prefirmada (MinIO/S3)",
    operation_id="createMediaUpload",
)
async def create_media_upload(
    request: Request,
    tree_id: UUID,
    payload: MediaUploadRequest,
) -> MediaUploadTicket:
    service = get_media_service(request)
    result = await service.create_upload_ticket(
        tree_id,
        filename=payload.filename,
        content_type=payload.content_type,
        size_bytes=payload.size_bytes,
        person_id=payload.person_id,
        role=payload.role.value if payload.role is not None else None,
    )
    return media_upload_ticket_to_schema(result)


@router.post(
    "/trees/{tree_id}/media/{media_id}/complete",
    response_model=MediaObject,
    summary="Finalizar subida y adjuntar media a persona",
    operation_id="completeMediaUpload",
)
async def complete_media_upload(
    request: Request,
    tree_id: UUID,
    media_id: UUID,
    payload: Annotated[CompleteMediaUploadRequest | None, Body()] = None,
) -> MediaObject:
    service = get_media_service(request)
    settings: Settings = get_settings(request)
    if payload is None:
        media = await service.complete_upload(tree_id, media_id)
    else:
        fields_set = payload.model_fields_set
        has_person = "person_id" in fields_set
        has_role = "role" in fields_set and payload.role is not None
        if has_person and has_role:
            assert payload.role is not None
            media = await service.complete_upload(
                tree_id,
                media_id,
                person_id=payload.person_id,
                role=payload.role.value,
            )
        elif has_person:
            media = await service.complete_upload(
                tree_id, media_id, person_id=payload.person_id
            )
        elif has_role:
            assert payload.role is not None
            media = await service.complete_upload(
                tree_id, media_id, role=payload.role.value
            )
        else:
            media = await service.complete_upload(tree_id, media_id)
    return media_object_to_schema(media, settings)


@router.get(
    "/trees/{tree_id}/media",
    response_model=MediaListResponse,
    summary="Listar media del árbol (filtro opcional person_id)",
    operation_id="listMedia",
)
async def list_media(
    request: Request,
    tree_id: UUID,
    person_id: Annotated[UUID | None, Query()] = None,
) -> MediaListResponse:
    service = get_media_service(request)
    settings: Settings = get_settings(request)
    items = await service.list_media(tree_id, person_id=person_id)
    return MediaListResponse(
        media=[media_object_to_schema(item, settings) for item in items]
    )


@router.get(
    "/media/{media_id}/content",
    response_class=Response,
    responses={
        200: {
            "description": "Contenido binario",
            "content": {
                "application/octet-stream": {
                    "schema": {"type": "string", "format": "binary"}
                }
            },
        }
    },
    summary="Descargar contenido binario del media",
    operation_id="getMediaContent",
)
async def get_media_content(request: Request, media_id: UUID) -> Response:
    service = get_media_service(request)
    result = await service.get_media_content(media_id)
    media = result.media
    return Response(
        content=result.content,
        media_type=media.content_type,
        headers={
            "Content-Disposition": _content_disposition(media.filename),
            "Content-Length": str(len(result.content)),
        },
    )
