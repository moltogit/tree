"""FastAPI application factory."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from tree_app import __version__
from tree_app.application.ai.query_service import AiQueryService
from tree_app.application.ports.embedding import EmbeddingPort
from tree_app.application.ports.llm import LLMPort
from tree_app.application.ports.storage import MediaStoragePort
from tree_app.application.ports.vector import VectorStorePort
from tree_app.application.resolution.service import ResolutionService
from tree_app.application.services.analytics_service import AnalyticsService
from tree_app.application.services.external_genealogy_service import (
    ExternalGenealogyService,
)
from tree_app.application.services.graph_service import TreeService
from tree_app.application.services.readiness import ReadinessService
from tree_app.infrastructure.ai.factory import (
    build_embedding_provider,
    build_llm_provider,
)
from tree_app.infrastructure.auth.service import ShareService
from tree_app.infrastructure.config import Settings, get_settings
from tree_app.infrastructure.db.snapshots.service import SnapshotService
from tree_app.infrastructure.db.wiring import (
    DatabaseResources,
    build_database_resources,
)
from tree_app.infrastructure.external.registry import (
    build_default_external_providers,
)
from tree_app.infrastructure.gedcom.service import GedcomService
from tree_app.infrastructure.http.errors import register_exception_handlers
from tree_app.infrastructure.http.middleware import (
    CORRELATION_HEADER,
    CorrelationIdMiddleware,
    SecurityHeadersMiddleware,
)
from tree_app.infrastructure.http.rate_limit import (
    RateLimiter,
    RateLimiterBackend,
    RateLimitMiddleware,
    build_exempt_paths,
)
from tree_app.infrastructure.http.routes.ai import router as ai_router
from tree_app.infrastructure.http.routes.analytics import router as analytics_router
from tree_app.infrastructure.http.routes.connectors import router as connectors_router
from tree_app.infrastructure.http.routes.gedcom import router as gedcom_router
from tree_app.infrastructure.http.routes.health import router as health_router
from tree_app.infrastructure.http.routes.links import router as links_router
from tree_app.infrastructure.http.routes.media import router as media_router
from tree_app.infrastructure.http.routes.metrics import router as metrics_router
from tree_app.infrastructure.http.routes.persons import router as persons_router
from tree_app.infrastructure.http.routes.resolution import router as resolution_router
from tree_app.infrastructure.http.routes.sharing import router as sharing_router
from tree_app.infrastructure.http.routes.snapshots import router as snapshots_router
from tree_app.infrastructure.http.routes.sources import router as sources_router
from tree_app.infrastructure.http.routes.trees import router as trees_router
from tree_app.infrastructure.http.routes.undo import router as undo_router
from tree_app.infrastructure.http.subgraph_reader import SubgraphReader
from tree_app.infrastructure.logging import configure_logging
from tree_app.infrastructure.observability.metrics import (
    METRICS,
    MetricsMiddleware,
)
from tree_app.infrastructure.observability.tracing import (
    setup_tracing,
    shutdown_tracing,
)
from tree_app.infrastructure.outbox.processor import OutboxProcessor
from tree_app.infrastructure.readiness import build_readiness_service
from tree_app.infrastructure.storage.service import MediaService
from tree_app.infrastructure.storage.sources import SourceService

logger = structlog.get_logger(__name__)


def _normalize_prefix(prefix: str) -> str:
    cleaned = prefix.strip()
    if not cleaned or cleaned == "/":
        return ""
    if not cleaned.startswith("/"):
        cleaned = "/" + cleaned
    return cleaned.rstrip("/")


async def _inline_outbox_relay(
    processor: OutboxProcessor, interval: float
) -> None:
    """Poll the transactional outbox forever, logging and surviving errors."""
    while True:
        try:
            await processor.process_pending()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("outbox_inline_relay_error", exc_info=True)
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application lifespan: inline outbox relay and resource disposal.

    The inline relay only starts outside ``env=test`` (and when a processor is
    wired) so tests that enter the lifespan without a database never poll it.
    """
    settings: Settings = app.state.settings
    processor: OutboxProcessor | None = getattr(
        app.state, "outbox_processor", None
    )
    relay_task: asyncio.Task[None] | None = None
    if (
        settings.outbox_inline_relay
        and settings.env != "test"
        and processor is not None
    ):
        interval = max(0.2, settings.outbox_poll_interval)
        relay_task = asyncio.create_task(
            _inline_outbox_relay(processor, interval)
        )
    try:
        yield
    finally:
        if relay_task is not None:
            relay_task.cancel()
            with suppress(asyncio.CancelledError):
                await relay_task
        resources: DatabaseResources | None = app.state.database_resources
        if resources is not None:
            await resources.dispose()
        limiter = getattr(app.state, "rate_limiter", None)
        if isinstance(limiter, RateLimiter):
            await limiter.aclose()
        shutdown_tracing()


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
    vector_store: VectorStorePort | None = None,
    embedding_provider: EmbeddingPort | None = None,
    outbox_processor: OutboxProcessor | None = None,
    llm_provider: LLMPort | None = None,
    ai_query_service: AiQueryService | None = None,
    resolution_service: ResolutionService | None = None,
    analytics_service: AnalyticsService | None = None,
    external_service: ExternalGenealogyService | None = None,
    rate_limiter: RateLimiterBackend | None = None,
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
    app.state.metrics = METRICS if resolved_settings.metrics_enabled else None
    resolved_rate_limiter: RateLimiterBackend | None = None
    if resolved_settings.rate_limit_per_minute > 0:
        resolved_rate_limiter = (
            rate_limiter
            if rate_limiter is not None
            else RateLimiter(
                resolved_settings.rate_limit_per_minute,
                redis_url=resolved_settings.redis_url,
            )
        )
    app.state.rate_limiter = resolved_rate_limiter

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
    if resources is not None:
        resolved_embedding: EmbeddingPort = (
            embedding_provider
            if embedding_provider is not None
            else resources.embedding_provider
        )
        effective_vector_store: VectorStorePort = (
            vector_store if vector_store is not None else resources.vector_store
        )
        resolved_vector_store: VectorStorePort | None = effective_vector_store
        if outbox_processor is not None:
            resolved_outbox_processor: OutboxProcessor | None = outbox_processor
        elif embedding_provider is None and vector_store is None:
            resolved_outbox_processor = resources.outbox_processor
        else:
            resolved_outbox_processor = OutboxProcessor(
                resources.session_factory,
                resources.tree_service,
                resolved_embedding,
                effective_vector_store,
                resolved_settings,
            )
        resolved_llm: LLMPort = (
            llm_provider if llm_provider is not None else resources.llm_provider
        )
    else:
        resolved_embedding = (
            embedding_provider
            if embedding_provider is not None
            else build_embedding_provider(resolved_settings)
        )
        resolved_vector_store = vector_store
        resolved_outbox_processor = outbox_processor
        resolved_llm = (
            llm_provider
            if llm_provider is not None
            else build_llm_provider(resolved_settings)
        )

    resolved_ai_query_service: AiQueryService | None = ai_query_service
    if resolved_ai_query_service is None:
        if (
            resources is not None
            and tree_service is None
            and embedding_provider is None
            and vector_store is None
            and llm_provider is None
        ):
            resolved_ai_query_service = resources.ai_query_service
        elif resolved_tree_service is not None and resolved_vector_store is not None:
            resolved_ai_query_service = AiQueryService(
                resolved_tree_service,
                resolved_vector_store,
                resolved_embedding,
                resolved_llm,
                resolved_settings,
            )
    resolved_resolution_service: ResolutionService | None = resolution_service
    if resolved_resolution_service is None and resources is not None:
        resolved_resolution_service = resources.resolution_service
    if (
        resolved_resolution_service is None
        and resolved_tree_service is not None
        and resolved_snapshot_service is not None
        and resolved_vector_store is not None
    ):
        resolved_resolution_service = ResolutionService(
            resolved_tree_service, resolved_snapshot_service, resolved_vector_store
        )
    resolved_analytics_service: AnalyticsService | None = analytics_service
    if resolved_analytics_service is None and resources is not None:
        resolved_analytics_service = resources.analytics_service
    if resolved_analytics_service is None and resolved_tree_service is not None:
        resolved_analytics_service = AnalyticsService(resolved_tree_service)
    resolved_external_service: ExternalGenealogyService | None = external_service
    if resolved_external_service is None and resources is not None:
        resolved_external_service = resources.external_service
    if resolved_external_service is None and resolved_tree_service is not None:
        resolved_external_service = ExternalGenealogyService(
            resolved_tree_service,
            build_default_external_providers(resolved_settings),
        )
    app.state.database_resources = resources
    app.state.subgraph_reader = (
        SubgraphReader(resources.engine, resolved_settings)
        if resources is not None
        else None
    )
    app.state.tree_service = resolved_tree_service
    app.state.share_service = resolved_share_service
    app.state.snapshot_service = resolved_snapshot_service
    app.state.storage = resolved_storage
    app.state.media_service = resolved_media_service
    app.state.source_service = resolved_source_service
    app.state.gedcom_service = resolved_gedcom_service
    app.state.embedding_provider = resolved_embedding
    app.state.vector_store = resolved_vector_store
    app.state.outbox_processor = resolved_outbox_processor
    app.state.llm_provider = resolved_llm
    app.state.ai_query_service = resolved_ai_query_service
    app.state.resolution_service = resolved_resolution_service
    app.state.analytics_service = resolved_analytics_service
    app.state.external_service = resolved_external_service

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved_settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[CORRELATION_HEADER],
    )
    if resolved_rate_limiter is not None:
        app.add_middleware(
            RateLimitMiddleware,
            limiter=resolved_rate_limiter,
            exempt_paths=build_exempt_paths(resolved_settings.api_prefix),
        )
    app.add_middleware(CorrelationIdMiddleware)
    if resolved_settings.security_headers:
        app.add_middleware(SecurityHeadersMiddleware)
    if resolved_settings.metrics_enabled:
        app.add_middleware(MetricsMiddleware)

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
    app.include_router(ai_router, prefix=prefix)
    app.include_router(resolution_router, prefix=prefix)
    app.include_router(analytics_router, prefix=prefix)
    app.include_router(connectors_router, prefix=prefix)
    app.include_router(metrics_router)
    app.state.tracer_provider = setup_tracing(app, resolved_settings)
    return app
