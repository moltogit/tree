"""Source citation use cases: attach, list and delete documentary sources."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tree_app.application.services.graph_service import TreeService
from tree_app.domain.errors import (
    NotFoundError,
    TreeMismatchError,
    ValidationError,
)
from tree_app.domain.sources import MediaStatus, SourceCitation
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.models import (
    MediaObjectModel,
    SourceCitationModel,
)


def source_from_row(row: SourceCitationModel) -> SourceCitation:
    """Rehydrate a domain SourceCitation from a SQLAlchemy row."""
    return SourceCitation(
        id=row.id,
        tree_id=row.tree_id,
        person_id=row.person_id,
        media_object_id=row.media_object_id,
        title=row.title,
        url=row.url,
        citation_text=row.citation_text,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class SourceService:
    """Use cases for legal/documentary source citations."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        tree_service: TreeService,
        settings: Settings | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._tree_service = tree_service
        self._settings = settings

    async def _require_person_in_tree(
        self, tree_id: UUID, person_id: UUID
    ) -> UUID:
        person = await self._tree_service.get_person(person_id)
        if person.tree_id != tree_id:
            raise TreeMismatchError("Person does not belong to tree")
        return person.id

    async def _require_media_in_tree(
        self, tree_id: UUID, media_object_id: UUID
    ) -> None:
        async with self._session_factory() as session:
            row = await session.get(MediaObjectModel, media_object_id)
        if row is None:
            raise NotFoundError("Media not found", code="media_not_found")
        if row.tree_id != tree_id:
            raise TreeMismatchError("Media object does not belong to tree")
        if row.status != MediaStatus.READY.value:
            raise ValidationError(
                "Media object is not ready", code="media_not_ready"
            )

    async def create_source(
        self,
        tree_id: UUID,
        *,
        title: str,
        person_id: UUID | None = None,
        media_object_id: UUID | None = None,
        url: str | None = None,
        citation_text: str | None = None,
    ) -> SourceCitation:
        """Validate references and persist a new source citation."""
        await self._tree_service.get_tree(tree_id)
        if person_id is not None:
            await self._require_person_in_tree(tree_id, person_id)
        if media_object_id is not None:
            await self._require_media_in_tree(tree_id, media_object_id)
        source = SourceCitation.create(
            tree_id,
            person_id=person_id,
            media_object_id=media_object_id,
            title=title,
            url=url,
            citation_text=citation_text,
        )
        async with self._session_factory() as session:
            try:
                session.add(
                    SourceCitationModel(
                        id=source.id,
                        tree_id=source.tree_id,
                        person_id=source.person_id,
                        media_object_id=source.media_object_id,
                        title=source.title,
                        url=source.url,
                        citation_text=source.citation_text,
                        created_at=source.created_at,
                        updated_at=source.updated_at,
                    )
                )
                await session.commit()
            except Exception:
                await session.rollback()
                raise
        return source

    async def list_sources(
        self, tree_id: UUID, person_id: UUID | None = None
    ) -> list[SourceCitation]:
        """List citations of a tree newest-first, optionally filtered by person."""
        await self._tree_service.get_tree(tree_id)
        async with self._session_factory() as session:
            statement = select(SourceCitationModel).where(
                SourceCitationModel.tree_id == tree_id
            )
            if person_id is not None:
                statement = statement.where(
                    SourceCitationModel.person_id == person_id
                )
            statement = statement.order_by(
                SourceCitationModel.created_at.desc(),
                SourceCitationModel.id.desc(),
            )
            result = await session.scalars(statement)
            return [source_from_row(row) for row in result.all()]

    async def delete_source(self, source_id: UUID) -> UUID:
        """Hard-delete a citation, raising NotFound when absent."""
        async with self._session_factory() as session:
            try:
                row = await session.get(SourceCitationModel, source_id)
                if row is None:
                    raise NotFoundError(
                        "Source not found", code="source_not_found"
                    )
                await session.delete(row)
                await session.commit()
            except Exception:
                await session.rollback()
                raise
        return source_id


SourcesService = SourceService
