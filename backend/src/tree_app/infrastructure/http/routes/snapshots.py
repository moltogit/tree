"""Snapshot endpoints: list, create and atomically restore tree mementos."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Request

from tree_app.infrastructure.http.converters import (
    restore_snapshot_response,
    snapshot_to_schema,
)
from tree_app.infrastructure.http.dependencies import get_snapshot_service
from tree_app.infrastructure.http.schemas import (
    CreateSnapshotRequest,
    RestoreSnapshotResponse,
    Snapshot,
    SnapshotListResponse,
)

router = APIRouter(tags=["snapshots"])


@router.get(
    "/trees/{tree_id}/snapshots",
    response_model=SnapshotListResponse,
    summary="Listar snapshots del árbol (más recientes primero)",
    operation_id="listSnapshots",
)
async def list_snapshots(
    request: Request, tree_id: UUID
) -> SnapshotListResponse:
    service = get_snapshot_service(request)
    snapshots = await service.list_snapshots(tree_id)
    return SnapshotListResponse(
        snapshots=[snapshot_to_schema(snapshot) for snapshot in snapshots]
    )


@router.post(
    "/trees/{tree_id}/snapshots",
    response_model=Snapshot,
    status_code=201,
    summary="Crear snapshot manual (Memento)",
    operation_id="createSnapshot",
)
async def create_snapshot(
    request: Request,
    tree_id: UUID,
    payload: Annotated[CreateSnapshotRequest | None, Body()] = None,
) -> Snapshot:
    service = get_snapshot_service(request)
    body = payload if payload is not None else CreateSnapshotRequest()
    snapshot = await service.create_snapshot(
        tree_id, label=body.label, reason=body.reason
    )
    return snapshot_to_schema(snapshot)


@router.post(
    "/trees/{tree_id}/snapshots/{snapshot_id}/restore",
    response_model=RestoreSnapshotResponse,
    summary="Restaurar árbol desde snapshot atómicamente",
    operation_id="restoreSnapshot",
)
async def restore_snapshot(
    request: Request, tree_id: UUID, snapshot_id: UUID
) -> RestoreSnapshotResponse:
    service = get_snapshot_service(request)
    result = await service.restore_snapshot(tree_id, snapshot_id)
    return restore_snapshot_response(result)
