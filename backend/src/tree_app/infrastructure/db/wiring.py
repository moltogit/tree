"""Database resource wiring for the HTTP composition root."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from tree_app.application.services.graph_service import TreeService
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.session import (
    create_async_engine_from_settings,
    create_session_factory,
)
from tree_app.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory


@dataclass(slots=True)
class DatabaseResources:
    """Long-lived database resources owned by the application process."""

    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    tree_service: TreeService

    async def dispose(self) -> None:
        await self.engine.dispose()


def build_database_resources(settings: Settings) -> DatabaseResources:
    """Construct lazy database resources without opening a connection."""
    engine = create_async_engine_from_settings(settings)
    session_factory = create_session_factory(engine)
    uow_factory = SqlAlchemyUnitOfWorkFactory(session_factory)
    tree_service = TreeService(uow_factory)
    return DatabaseResources(
        engine=engine,
        session_factory=session_factory,
        tree_service=tree_service,
    )
