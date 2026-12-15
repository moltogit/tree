"""Person endpoints: quick create, get, partial update and soft delete."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Request

from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http.converters import (
    fuzzy_date_from_schema,
    gender_from_schema,
    link_to_schema,
    person_to_schema,
    point_from_schema,
    union_to_schema,
)
from tree_app.infrastructure.http.dependencies import get_settings, get_tree_service
from tree_app.infrastructure.http.schemas import (
    DeletePersonResponse,
    Person,
    QuickCreatePersonRequest,
    QuickCreatePersonResponse,
    UpdatePersonRequest,
    UpdatePersonResponse,
)

router = APIRouter(tags=["persons"])


@router.post(
    "/trees/{tree_id}/persons/quick",
    response_model=QuickCreatePersonResponse,
    status_code=201,
    summary="Crear persona (y opcionalmente un familiar conectado) en una sola llamada",
    operation_id="quickCreatePerson",
)
async def quick_create_person(
    request: Request,
    tree_id: UUID,
    payload: QuickCreatePersonRequest,
) -> QuickCreatePersonResponse:
    service = get_tree_service(request)
    settings: Settings = get_settings(request)
    result = await service.quick_create_person(
        tree_id,
        display_name=payload.display_name,
        position=point_from_schema(payload.position),
        relative_to_person_id=payload.relative_to_person_id,
        relation_kind=(
            payload.relation_kind.value if payload.relation_kind is not None else None
        ),
    )
    return QuickCreatePersonResponse(
        person=person_to_schema(result.person, settings),
        links=[link_to_schema(link) for link in result.links],
        union=(
            union_to_schema(result.union) if result.union is not None else None
        ),
        undo_token=result.undo_token,
    )


@router.get(
    "/persons/{person_id}",
    response_model=Person,
    summary="Obtener persona",
    operation_id="getPerson",
)
async def get_person(request: Request, person_id: UUID) -> Person:
    service = get_tree_service(request)
    settings: Settings = get_settings(request)
    person = await service.get_person(person_id)
    return person_to_schema(person, settings)


@router.patch(
    "/persons/{person_id}",
    response_model=UpdatePersonResponse,
    summary="Actualización parcial (autosave campo por campo)",
    operation_id="updatePerson",
)
async def update_person(
    request: Request,
    person_id: UUID,
    payload: UpdatePersonRequest,
) -> UpdatePersonResponse:
    service = get_tree_service(request)
    settings: Settings = get_settings(request)
    changes: dict[str, object] = {}
    fields_set = payload.model_fields_set
    if "display_name" in fields_set:
        assert payload.display_name is not None
        changes["display_name"] = payload.display_name
    if "gender" in fields_set:
        assert payload.gender is not None
        changes["gender"] = gender_from_schema(payload.gender)
    if "birth_date" in fields_set:
        changes["birth_date"] = fuzzy_date_from_schema(payload.birth_date)
    if "death_date" in fields_set:
        changes["death_date"] = fuzzy_date_from_schema(payload.death_date)
    if "birth_place" in fields_set:
        changes["birth_place"] = payload.birth_place
    if "death_place" in fields_set:
        changes["death_place"] = payload.death_place
    if "notes" in fields_set:
        changes["notes"] = payload.notes
    if "position" in fields_set:
        changes["position"] = point_from_schema(payload.position)

    result = await service.update_person(person_id, changes)
    return UpdatePersonResponse(
        person=person_to_schema(result.person, settings),
        undo_token=result.undo_token,
    )


@router.delete(
    "/persons/{person_id}",
    response_model=DeletePersonResponse,
    summary="Soft-delete de persona con token de deshacer",
    operation_id="deletePerson",
)
async def delete_person(request: Request, person_id: UUID) -> DeletePersonResponse:
    service = get_tree_service(request)
    result = await service.delete_person(person_id)
    return DeletePersonResponse(
        deleted_person_id=result.deleted_person_id,
        undo_token=result.undo_token,
    )
