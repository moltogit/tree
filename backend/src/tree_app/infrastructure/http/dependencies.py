"""FastAPI dependencies for graph routes."""

from __future__ import annotations

from fastapi import Request

from tree_app.application.ai.query_service import AiQueryService
from tree_app.application.resolution.service import ResolutionService
from tree_app.application.services.analytics_service import AnalyticsService
from tree_app.application.services.external_genealogy_service import (
    ExternalGenealogyService,
)
from tree_app.application.services.graph_service import TreeService
from tree_app.infrastructure.auth.service import ShareService
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.snapshots.service import SnapshotService
from tree_app.infrastructure.gedcom.service import GedcomService
from tree_app.infrastructure.http.errors import ApiProblem
from tree_app.infrastructure.storage.service import MediaService
from tree_app.infrastructure.storage.sources import SourceService


def get_tree_service(request: Request) -> TreeService:
    """Resolve the application TreeService from application state."""
    service: TreeService = request.app.state.tree_service
    return service


def get_share_service(request: Request) -> ShareService:
    """Resolve the application ShareService from application state."""
    service: ShareService = request.app.state.share_service
    return service


def get_snapshot_service(request: Request) -> SnapshotService:
    """Resolve the application SnapshotService from application state."""
    service: SnapshotService = request.app.state.snapshot_service
    return service


def get_settings(request: Request) -> Settings:
    """Resolve settings from application state."""
    settings: Settings = request.app.state.settings
    return settings


def get_media_service(request: Request) -> MediaService:
    """Resolve the MediaService from application state."""
    service: MediaService = request.app.state.media_service
    return service


def get_source_service(request: Request) -> SourceService:
    """Resolve the SourceService from application state."""
    service: SourceService = request.app.state.source_service
    return service


def get_gedcom_service(request: Request) -> GedcomService:
    """Resolve the GEDCOM anti-corruption service from application state."""
    service: GedcomService = request.app.state.gedcom_service
    return service


def get_ai_query_service(request: Request) -> AiQueryService:
    """Resolve the Graph-RAG query service from application state."""
    service: AiQueryService | None = getattr(
        request.app.state, "ai_query_service", None
    )
    if service is None:
        raise ApiProblem(
            status=503,
            title="Service Unavailable",
            detail="AI query service is not configured",
            code="provider_unavailable",
        )
    return service


def get_resolution_service(request: Request) -> ResolutionService:
    """Resolve the semantic duplicate resolution service from app state."""
    service: ResolutionService | None = getattr(
        request.app.state, "resolution_service", None
    )
    if service is None:
        raise ApiProblem(
            status=503,
            title="Service Unavailable",
            detail="Resolution service is not configured",
            code="provider_unavailable",
        )
    return service


def get_analytics_service(request: Request) -> AnalyticsService:
    """Resolve the analytics service from application state."""
    service: AnalyticsService | None = getattr(
        request.app.state, "analytics_service", None
    )
    if service is None:
        raise ApiProblem(
            status=503,
            title="Service Unavailable",
            detail="Analytics service is not configured",
            code="provider_unavailable",
        )
    return service


def get_external_service(request: Request) -> ExternalGenealogyService:
    """Resolve the external genealogy connector service from app state."""
    service: ExternalGenealogyService | None = getattr(
        request.app.state, "external_service", None
    )
    if service is None:
        raise ApiProblem(
            status=503,
            title="Service Unavailable",
            detail="External genealogy service is not configured",
            code="provider_unavailable",
        )
    return service
