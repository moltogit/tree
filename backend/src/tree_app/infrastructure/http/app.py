"""FastAPI application factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from tree_app import __version__
from tree_app.application.ports.storage import MediaStoragePort
from tree_app.application.services.graph_service import TreeService
from tree_app.application.services.readiness import ReadinessService
from tree_app.infrastructure.auth.service import ShareService
from tree_app.infrastructure.config import Settings, get_settings
from tree_app.infrastructure.db.snapshots.service import SnapshotService
from tree_app.infrastructure.db.wiring import (
    DatabaseResources,
    build_database_resources,
)
from tree_app.infrastructure.gedcom.service import GedcomService
from tree_app.infrastructure.http.errors import register_exception_handlers
from tree_app.infrastructure.http.middleware import (
    CORRELATION_HEADER,
    CorrelationIdMiddleware,
    SecurityHeadersMiddleware,
)
from tree_app.infrastructure.http.routes.gedcom import router as gedcom_router
from tree_app.infrastructure.http.routes.health import router as health_router
from tree_app.infrastructure.http.routes.links import router as links_router
from tree_app.infrastructure.http.routes.media import router as media_router
from tree_app.infrastructure.http.routes.persons import router as persons_router
from tree_app.infrastructure.http.routes.sharing import router as sharing_router
from tree_app.infrastructure.http.routes.snapshots import router as snapshots_router
from tree_app.infrastructure.http.routes.sources import router as sources_router
from tree_app.infrastructure.http.routes.trees import router as trees_router
from tree_app.infrastructure.http.routes.undo import router as undo_router
from tree_app.infrastructure.logging import configure_logging
from tree_app.infrastructure.readiness import build_readiness_service
from tree_app.infrastructure.storage.service import MediaService
from tree_app.infrastructure.storage.sources import SourceService


def _normalize_prefix(prefix: str) -> str:
    cleaned = prefix.strip()
    if not cleaned or cleaned == "/":
        return ""
    if not cleaned.startswith("/"):
        cleaned = "/" + cleaned
    return cleaned.rstrip("/")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application lifespan: dispose lazily-created DB resources on shutdown."""
    try:
        yield
    finally:
        resources: DatabaseResources | None = app.state.database_resources
        if resources is not None:
            await resources.dispose()


def create_app(
    settings: Settings | None = None,
    readiness_service: ReadinessService | None = None,
    tree_service: TreeService | None = None,
    share_service: ShareService | None = None,
    snapshot_service: SnapshotService | None = None,
    media_service: MediaService | None = None,
    source_service: SourceService | None = None,
    gedcom_service: GedcomService | None = None,
    storage: MediaStoragePort | None = None,
) -> FastAPI:
    """Create and wire the Tree FastAPI application without connecting to dependencies."""
    resolved_settings = settings if settings is not None else get_settings()
    configure_logging(resolved_settings)

    app = FastAPI(
        title="Tree API",
        version=__version__,
        description="API de la plataforma genealógica Tree",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.readiness_service = (
        readiness_service
        if readiness_service is not None
        else build_readiness_service(resolved_settings)
    )

    resources: DatabaseResources | None = None
    resolved_tree_service: TreeService | None = tree_service
    if resolved_tree_service is None and resolved_settings.database_url.strip():
        resources = build_database_resources(resolved_settings)
        resolved_tree_service = resources.tree_service
    resolved_share_service: ShareService | None = share_service
    if resolved_share_service is None and resources is not None:
        resolved_share_service = resources.share_service
    resolved_snapshot_service: SnapshotService | None = snapshot_service
    if resolved_snapshot_service is None and resources is not None:
        resolved_snapshot_service = resources.snapshot_service
    resolved_storage: MediaStoragePort | None = (
        storage if storage is not None else (resources.storage if resources is not None else None)
    )
    resolved_media_service: MediaService | None = media_service
    if resolved_media_service is None and resources is not None:
        if storage is not None and storage is not resources.storage:
            resolved_media_service = MediaService(
                resources.session_factory,
                storage,
                resources.tree_service,
                resolved_settings,
            )
        else:
            resolved_media_service = resources.media_service
    resolved_source_service: SourceService | None = source_service
    if resolved_source_service is None and resources is not None:
        resolved_source_service = resources.source_service
    resolved_gedcom_service: GedcomService | None = gedcom_service
    if resolved_gedcom_service is None and resources is not None:
        resolved_gedcom_service = resources.gedcom_service
    app.state.database_resources = resources
    app.state.tree_service = resolved_tree_service
    app.state.share_service = resolved_share_service
    app.state.snapshot_service = resolved_snapshot_service
    app.state.storage = resolved_storage
    app.state.media_service = resolved_media_service
    app.state.source_service = resolved_source_service
    app.state.gedcom_service = resolved_gedcom_service

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved_settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[CORRELATION_HEADER],
    )
    if resolved_settings.security_headers:
        app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(CorrelationIdMiddleware)

    register_exception_handlers(app)
    prefix = _normalize_prefix(resolved_settings.api_prefix)
    app.include_router(health_router, prefix=prefix)
    app.include_router(trees_router, prefix=prefix)
    app.include_router(persons_router, prefix=prefix)
    app.include_router(links_router, prefix=prefix)
    app.include_router(undo_router, prefix=prefix)
    app.include_router(sharing_router, prefix=prefix)
    app.include_router(snapshots_router, prefix=prefix)
    app.include_router(media_router, prefix=prefix)
    app.include_router(sources_router, prefix=prefix)
    app.include_router(gedcom_router, prefix=prefix)
    return app
