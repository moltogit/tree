"""Undo endpoint for reversible graph operations."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, Request

from tree_app.infrastructure.http.dependencies import get_tree_service
from tree_app.infrastructure.http.schemas import UndoAction, UndoResponse

router = APIRouter(tags=["undo"])


@router.post(
    "/trees/{tree_id}/undo/{undo_token}",
    response_model=UndoResponse,
    summary="Revertir una operación estructural mediante su token",
    operation_id="undoOperation",
)
async def undo_operation(
    request: Request,
    tree_id: UUID,
    undo_token: Annotated[str, Path(min_length=1, max_length=128)],
) -> UndoResponse:
    service = get_tree_service(request)
    result = await service.undo(tree_id, undo_token)
    return UndoResponse(
        undone=result.undone,
        action=UndoAction(result.action),
        tree_id=result.tree_id,
    )
