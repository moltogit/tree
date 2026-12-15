"""Tree CRUD and subgraph endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Query, Request
from fastapi.responses import Response

from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http.converters import (
    person_to_schema,
    subgraph_to_json_bytes,
    tree_to_schema,
)
from tree_app.infrastructure.http.dependencies import get_settings, get_tree_service
from tree_app.infrastructure.http.schemas import (
    CreateTreeRequest,
    CreateTreeResponse,
    SubgraphResponse,
    Tree,
    TreeListResponse,
    UpdateTreeRequest,
)
from tree_app.infrastructure.http.subgraph_reader import SubgraphReader

router = APIRouter(tags=["trees"])


@router.get(
    "/trees",
    response_model=TreeListResponse,
    summary="Listar árboles",
    operation_id="listTrees",
)
async def list_trees(request: Request) -> TreeListResponse:
    service = get_tree_service(request)
    trees = await service.list_trees()
    return TreeListResponse(trees=[tree_to_schema(tree) for tree in trees])


@router.post(
    "/trees",
    response_model=CreateTreeResponse,
    status_code=201,
    summary="Crear árbol con persona raíz (onboarding cero)",
    operation_id="createTree",
)
async def create_tree(
    request: Request,
    payload: Annotated[CreateTreeRequest | None, Body()] = None,
) -> CreateTreeResponse:
    service = get_tree_service(request)
    settings: Settings = get_settings(request)
    body = payload if payload is not None else CreateTreeRequest()
    result = await service.create_tree(
        name=body.name,
        create_root_person=body.create_root_person,
    )
    return CreateTreeResponse(
        tree=tree_to_schema(result.tree),
        root_person=(
            person_to_schema(result.root_person, settings)
            if result.root_person is not None
            else None
        ),
    )


@router.get(
    "/trees/{tree_id}",
    response_model=Tree,
    summary="Obtener árbol",
    operation_id="getTree",
)
async def get_tree(request: Request, tree_id: UUID) -> Tree:
    service = get_tree_service(request)
    tree = await service.get_tree(tree_id)
    return tree_to_schema(tree)


@router.patch(
    "/trees/{tree_id}",
    response_model=Tree,
    summary="Actualizar nombre del árbol",
    operation_id="updateTree",
)
async def update_tree(
    request: Request,
    tree_id: UUID,
    payload: UpdateTreeRequest,
) -> Tree:
    service = get_tree_service(request)
    tree = await service.update_tree(tree_id, payload.name)
    return tree_to_schema(tree)


@router.get(
    "/trees/{tree_id}/subgraph",
    response_model=SubgraphResponse,
    summary="Obtener subgrafo del árbol para el canvas",
    operation_id="getSubgraph",
)
async def get_subgraph(
    request: Request,
    tree_id: UUID,
    root_person_id: Annotated[UUID | None, Query()] = None,
    depth: Annotated[int, Query(ge=1, le=12)] = 12,
) -> Response:
    settings: Settings = get_settings(request)
    reader: SubgraphReader | None = getattr(
        request.app.state, "subgraph_reader", None
    )
    if reader is not None and root_person_id is None:
        content = await reader.render_json(tree_id)
        return Response(content=content, media_type="application/json")
    service = get_tree_service(request)
    view = await service.get_subgraph(
        tree_id,
        root_person_id=root_person_id,
        depth=depth,
    )
    return Response(
        content=subgraph_to_json_bytes(view, settings),
        media_type="application/json",
    )
