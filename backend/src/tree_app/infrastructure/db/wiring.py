"""Database resource wiring for the HTTP composition root."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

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
from tree_app.infrastructure.ai.factory import (
    build_embedding_provider,
    build_llm_provider,
)
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.session import (
    create_async_engine_from_settings,
    create_session_factory,
)
from tree_app.infrastructure.db.snapshots.service import SnapshotService
from tree_app.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from tree_app.infrastructure.external.registry import (
    build_default_external_providers,
)
from tree_app.infrastructure.gedcom.service import GedcomService
from tree_app.infrastructure.outbox.processor import OutboxProcessor
from tree_app.infrastructure.storage.s3 import build_media_storage
from tree_app.infrastructure.storage.service import MediaService
from tree_app.infrastructure.storage.sources import SourceService
from tree_app.infrastructure.vector.store import PgVectorStore

if TYPE_CHECKING:
    from tree_app.infrastructure.auth.service import ShareService


@dataclass(slots=True)
class DatabaseResources:
    """Long-lived database resources owned by the application process."""

    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    tree_service: TreeService
    share_service: ShareService
    snapshot_service: SnapshotService
    storage: MediaStoragePort
    media_service: MediaService
    source_service: SourceService
    gedcom_service: GedcomService
    embedding_provider: EmbeddingPort
    vector_store: VectorStorePort
    outbox_processor: OutboxProcessor
    llm_provider: LLMPort
    ai_query_service: AiQueryService
    resolution_service: ResolutionService
    analytics_service: AnalyticsService
    external_service: ExternalGenealogyService

    async def dispose(self) -> None:
        await self.engine.dispose()


def build_database_resources(settings: Settings) -> DatabaseResources:
    """Construct lazy database resources without opening a connection.

    W2-M4 (GEDCOM import) can create an automatic pre-import snapshot via
    ``resources.snapshot_service.create_snapshot(tree_id, reason="gedcom_import")``
    before mutating the tree, using the same session/transaction boundaries
    exposed by this resource bundle.
    """
    from tree_app.infrastructure.auth.service import ShareService

    engine = create_async_engine_from_settings(settings)
    session_factory = create_session_factory(engine)
    uow_factory = SqlAlchemyUnitOfWorkFactory(session_factory)
    tree_service = TreeService(uow_factory)
    share_service = ShareService(session_factory, tree_service, settings)
    snapshot_service = SnapshotService(session_factory, tree_service)
    storage = build_media_storage(settings)
    media_service = MediaService(
        session_factory, storage, tree_service, settings
    )
    source_service = SourceService(session_factory, tree_service, settings)
    gedcom_service = GedcomService(
        session_factory, tree_service, snapshot_service, settings
    )
    embedding_provider = build_embedding_provider(settings)
    vector_store: VectorStorePort = PgVectorStore(session_factory)
    outbox_processor = OutboxProcessor(
        session_factory,
        tree_service,
        embedding_provider,
        vector_store,
        settings,
    )
    llm_provider = build_llm_provider(settings)
    ai_query_service = AiQueryService(
        tree_service,
        vector_store,
        embedding_provider,
        llm_provider,
        settings,
    )
    resolution_service = ResolutionService(
        tree_service, snapshot_service, vector_store
    )
    analytics_service = AnalyticsService(tree_service)
    external_service = ExternalGenealogyService(
        tree_service, build_default_external_providers(settings)
    )
    return DatabaseResources(
        engine=engine,
        session_factory=session_factory,
        tree_service=tree_service,
        share_service=share_service,
        snapshot_service=snapshot_service,
        storage=storage,
        media_service=media_service,
        source_service=source_service,
        gedcom_service=gedcom_service,
        embedding_provider=embedding_provider,
        vector_store=vector_store,
        outbox_processor=outbox_processor,
        llm_provider=llm_provider,
        ai_query_service=ai_query_service,
        resolution_service=resolution_service,
        analytics_service=analytics_service,
        external_service=external_service,
    )
