"""SQLAlchemy transactional unit of work implementation."""

from __future__ import annotations

from types import TracebackType

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tree_app.application.ports.graph import UnitOfWork
from tree_app.infrastructure.db.repositories import (
    SqlAlchemyOutboxRepository,
    SqlAlchemyPersonRepository,
    SqlAlchemyTreeRepository,
    SqlAlchemyUndoRepository,
    SqlAlchemyUnionRepository,
)


class SqlAlchemyUnitOfWork:
    """One AsyncSession per use case, committed explicitly by the service."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session = session_factory()
        self.trees = SqlAlchemyTreeRepository(self._session)
        self.persons = SqlAlchemyPersonRepository(self._session)
        self.unions = SqlAlchemyUnionRepository(self._session)
        self.undo = SqlAlchemyUndoRepository(self._session)
        self.outbox = SqlAlchemyOutboxRepository(self._session)

    async def __aenter__(self) -> SqlAlchemyUnitOfWork:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        try:
            if exc_type is not None:
                await self._session.rollback()
        finally:
            await self._session.close()

    async def commit(self) -> None:
        await self._session.commit()

    async def rollback(self) -> None:
        await self._session.rollback()


class SqlAlchemyUnitOfWorkFactory:
    """Callable factory accepted by TreeService."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    def __call__(self) -> UnitOfWork:
        return SqlAlchemyUnitOfWork(self._session_factory)
