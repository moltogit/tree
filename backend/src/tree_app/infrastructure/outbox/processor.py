"""Outbox event processor: indexes graph changes into pgvector documents."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tree_app.application.ports.embedding import EmbeddingPort
from tree_app.application.ports.outbox import GraphEvent, GraphEventType
from tree_app.application.ports.vector import VectorStorePort
from tree_app.application.services.graph_service import TreeService
from tree_app.domain.sources import SourceCitation
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.models import SourceCitationModel
from tree_app.infrastructure.db.repositories import SqlAlchemyOutboxRepository
from tree_app.infrastructure.observability.metrics import (
    record_outbox_event_processed,
    set_outbox_pending_events,
)
from tree_app.infrastructure.storage.sources import source_from_row
from tree_app.infrastructure.vector.narrative import build_person_context

_DOC_TYPE = "person_context"


class OutboxProcessor:
    """Processes pending outbox events and keeps rag_documents in sync."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        tree_service: TreeService,
        embedding_provider: EmbeddingPort,
        vector_store: VectorStorePort,
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._tree_service = tree_service
        self._embedding_provider = embedding_provider
        self._vector_store = vector_store
        self._settings = settings

    @staticmethod
    def _payload_uuid(
        payload: dict[str, object], key: str
    ) -> UUID | None:
        value = payload.get(key)
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError(f"Outbox payload field {key!r} must be a UUID string")
        return UUID(value)

    @staticmethod
    def _payload_uuid_list(
        payload: dict[str, object], key: str
    ) -> list[UUID]:
        value = payload.get(key)
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError(f"Outbox payload field {key!r} must be a list")
        result: list[UUID] = []
        for item in value:
            if not isinstance(item, str):
                raise ValueError(
                    f"Outbox payload field {key!r} must contain UUID strings"
                )
            result.append(UUID(item))
        return result

    def _event_person_ids(self, event: GraphEvent) -> list[UUID]:
        ids = self._payload_uuid_list(event.payload, "person_ids")
        primary = self._payload_uuid(event.payload, "person_id")
        if primary is not None and primary not in ids:
            ids.insert(0, primary)
        return ids

    async def _load_sources(
        self, tree_id: UUID, person_id: UUID | None = None
    ) -> list[SourceCitation]:
        async with self._session_factory() as session:
            statement = select(SourceCitationModel).where(
                SourceCitationModel.tree_id == tree_id
            )
            if person_id is not None:
                statement = statement.where(
                    SourceCitationModel.person_id == person_id
                )
            statement = statement.order_by(
                SourceCitationModel.created_at, SourceCitationModel.id
            )
            rows = await session.scalars(statement)
            return [source_from_row(row) for row in rows.all()]

    async def reindex_person(
        self, tree_id: UUID, person_id: UUID
    ) -> bool:
        """Index one active person, deleting their document when absent."""
        view = await self._tree_service.get_subgraph(tree_id)
        person = next(
            (item for item in view.persons if item.id == person_id), None
        )
        if person is None:
            await self._vector_store.delete_document(
                tree_id, person_id, _DOC_TYPE
            )
            return False
        sources = await self._load_sources(tree_id, person_id)
        content, metadata = build_person_context(view, person, sources)
        embeddings = await self._embedding_provider.embed([content])
        if len(embeddings) != 1:
            raise RuntimeError(
                "Embedding provider returned an unexpected number of vectors"
            )
        await self._vector_store.upsert_document(
            tree_id,
            person_id,
            content,
            embeddings[0],
            metadata=metadata,
            doc_type=_DOC_TYPE,
        )
        return True

    async def reindex_tree(self, tree_id: UUID) -> int:
        """Rebuild all person documents for a tree; returns indexed count."""
        view = await self._tree_service.get_subgraph(tree_id)
        if not view.persons:
            await self._vector_store.delete_missing(
                tree_id, set(), _DOC_TYPE
            )
            return 0

        all_sources = await self._load_sources(tree_id)
        sources_by_person: dict[UUID, list[SourceCitation]] = {}
        for source in all_sources:
            if source.person_id is not None:
                sources_by_person.setdefault(source.person_id, []).append(source)

        contents: list[str] = []
        metadata_list: list[dict[str, object]] = []
        person_ids: list[UUID] = []
        for person in view.persons:
            content, metadata = build_person_context(
                view, person, sources_by_person.get(person.id, [])
            )
            contents.append(content)
            metadata_list.append(metadata)
            person_ids.append(person.id)

        embeddings = await self._embedding_provider.embed(contents)
        if len(embeddings) != len(contents):
            raise RuntimeError(
                "Embedding provider returned an unexpected number of vectors"
            )
        for person_id, content, metadata, embedding in zip(
            person_ids, contents, metadata_list, embeddings, strict=True
        ):
            await self._vector_store.upsert_document(
                tree_id,
                person_id,
                content,
                embedding,
                metadata=metadata,
                doc_type=_DOC_TYPE,
            )
        await self._vector_store.delete_missing(
            tree_id, set(person_ids), _DOC_TYPE
        )
        return len(person_ids)

    async def _dispatch(self, event: GraphEvent) -> None:
        event_type = event.type
        if event_type in (
            GraphEventType.PERSON_CREATED,
            GraphEventType.PERSON_UPDATED,
        ):
            for person_id in self._event_person_ids(event):
                await self.reindex_person(event.tree_id, person_id)
        elif event_type == GraphEventType.PERSON_DELETED:
            primary = self._payload_uuid(event.payload, "person_id")
            if primary is not None:
                await self._vector_store.delete_document(
                    event.tree_id, primary, _DOC_TYPE
                )
            for person_id in self._event_person_ids(event):
                if person_id != primary:
                    await self.reindex_person(event.tree_id, person_id)
        elif event_type in (
            GraphEventType.LINK_CREATED,
            GraphEventType.LINK_DELETED,
        ):
            for person_id in self._event_person_ids(event):
                await self.reindex_person(event.tree_id, person_id)
        elif event_type == GraphEventType.PERSONS_MERGED:
            primary = self._payload_uuid(
                event.payload, "primary_person_id"
            )
            secondary = self._payload_uuid(
                event.payload, "secondary_person_id"
            )
            if secondary is not None:
                await self._vector_store.delete_document(
                    event.tree_id, secondary, _DOC_TYPE
                )
            if primary is not None:
                await self.reindex_person(event.tree_id, primary)
        elif event_type in (
            GraphEventType.TREE_RESTORED,
            GraphEventType.GEDCOM_IMPORTED,
        ):
            await self.reindex_tree(event.tree_id)
        else:
            raise ValueError(f"Unsupported outbox event type: {event_type!r}")

    async def process_pending(self, limit: int = 20) -> int:
        """Process a batch of pending events, returning successes.

        Failed events keep ``processed_at`` null, increment ``attempts`` and
        store ``last_error`` so a later poll retries them. The batch continues
        with the remaining events after a failure.
        """
        if limit <= 0:
            return 0
        processed = 0
        async with self._session_factory() as session:
            try:
                repository = SqlAlchemyOutboxRepository(session)
                events = await repository.claim_pending(limit)
                for event in events:
                    try:
                        await self._dispatch(event)
                    except Exception as exc:
                        await repository.mark_failed(
                            event.id, f"{type(exc).__name__}: {exc}"
                        )
                    else:
                        await repository.mark_processed(
                            event.id, datetime.now(UTC)
                        )
                        processed += 1
                        record_outbox_event_processed(1)
                set_outbox_pending_events(await repository.count_pending())
                await session.commit()
            except Exception:
                await session.rollback()
                raise
        return processed

    async def process_outbox_once(self, limit: int = 20) -> int:
        """Alias for process_pending used by workers and tests."""
        return await self.process_pending(limit)
