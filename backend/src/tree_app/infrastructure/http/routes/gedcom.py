"""GEDCOM import/export endpoints (snapshot-backed bidirectional ACL)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request

from tree_app.infrastructure.http.converters import (
    gedcom_export_result_to_schema,
    gedcom_import_result_to_schema,
)
from tree_app.infrastructure.http.dependencies import get_gedcom_service
from tree_app.infrastructure.http.schemas import (
    GedcomExportResponse,
    GedcomImportRequest,
    GedcomImportResponse,
    GedcomVersion,
)

router = APIRouter(tags=["gedcom"])


@router.post(
    "/trees/{tree_id}/gedcom/import",
    response_model=GedcomImportResponse,
    status_code=201,
    summary="Importar GEDCOM 5.5.1 / 7.0 (con snapshot automático previo)",
    operation_id="importGedcom",
)
async def import_gedcom(
    request: Request,
    tree_id: UUID,
    payload: GedcomImportRequest,
) -> GedcomImportResponse:
    service = get_gedcom_service(request)
    result = await service.import_gedcom(
        tree_id,
        gedcom=payload.gedcom,
        filename=payload.filename,
        mode=payload.mode.value,
    )
    return gedcom_import_result_to_schema(result)


@router.get(
    "/trees/{tree_id}/gedcom/export",
    response_model=GedcomExportResponse,
    summary="Exportar árbol a GEDCOM",
    operation_id="exportGedcom",
)
async def export_gedcom(
    request: Request,
    tree_id: UUID,
    version: Annotated[GedcomVersion, Query()] = GedcomVersion.V551,
) -> GedcomExportResponse:
    service = get_gedcom_service(request)
    result = await service.export_gedcom(tree_id, version=version.value)
    return gedcom_export_result_to_schema(result)
