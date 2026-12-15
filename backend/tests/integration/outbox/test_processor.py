"""Integration tests for the outbox processor and vector indexing pipeline."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import select

from tree_app.application.ports.outbox import GraphEvent, GraphEventType
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.models import OutboxEventModel
from tree_app.infrastructure.db.repositories import SqlAlchemyOutboxRepository
from tree_app.infrastructure.outbox.processor import OutboxProcessor

if TYPE_CHECKING:
    from tree_app.infrastructure.db.wiring import DatabaseResources

_FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "gedcom"


class _FlakyEmbedding:
    def __init__(self, delegate: object, failures: int = 1) -> None:
        self._delegate = delegate
        self.remaining_failures = failures
        self.calls = 0

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls += 1
        if self.remaining_failures > 0:
            self.remaining_failures -= 1
            raise RuntimeError("embedding service unavailable")
        result: list[list[float]] = await self._delegate.embed(texts)  # type: ignore[attr-defined]
        return result

    async def embed_query(self, text: str) -> list[float]:
        result: list[float] = await self._delegate.embed_query(text)  # type: ignore[attr-defined]
        return result


async def test_processor_indexes_updates_sources_and_deletes_person(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    processor = db.outbox_processor
    store = db.vector_store
    tree = (await svc.create_tree(name="Procesada")).tree
    root = (await svc.get_subgraph(tree.id)).persons[0]

    assert await processor.process_pending() == 1
    initial_doc = await store.get_document(tree.id, root.id)
    assert initial_doc is not None
    assert "Nombre: Sin nombre" in initial_doc.content
    assert initial_doc.metadata["person_id"] == str(root.id)

    await svc.update_person(
        root.id,
        {"display_name": "Ana Única", "notes": "Nota paleontología jurásica"},
    )
    assert await processor.process_outbox_once() == 1
    updated_doc = await store.get_document(tree.id, root.id)
    assert updated_doc is not None
    assert "Nota paleontología jurásica" in updated_doc.content
    assert "Nombre: Ana Única" in updated_doc.content
    assert updated_doc.metadata["name"] == "Ana Única"
    hits = await store.search_similar(
        tree.id,
        await db.embedding_provider.embed_query("paleontologia jurasica"),
        limit=3,
    )
    assert hits[0].person_id == root.id
    assert "Nota paleontología jurásica" in hits[0].content

    await db.source_service.create_source(
        tree.id,
        person_id=root.id,
        title="Partida de nacimiento",
        url="https://example.com/partida",
        citation_text="Registro civil",
    )
    assert await processor.reindex_person(tree.id, root.id) is True
    sourced_doc = await store.get_document(tree.id, root.id)
    assert sourced_doc is not None
    assert "Partida de nacimiento" in sourced_doc.content
    assert "https://example.com/partida" in sourced_doc.content

    other = (
        await svc.quick_create_person(tree.id, display_name="Temporal")
    ).person
    assert await processor.process_pending() == 1
    assert await store.get_document(tree.id, other.id) is not None
    await svc.delete_person(other.id)
    assert await processor.process_pending() == 1
    assert await store.get_document(tree.id, other.id) is None

    # Soft-deleted person reindex deletes a stale document.
    stale_embedding = await db.embedding_provider.embed_query("stale")
    await store.upsert_document(
        tree.id, other.id, "contenido viejo", stale_embedding
    )
    assert await processor.reindex_person(tree.id, other.id) is False
    assert await store.get_document(tree.id, other.id) is None


async def test_processor_reindexes_relatives_on_links_and_unlinks(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    processor = db.outbox_processor
    store = db.vector_store
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    ana = (
        await svc.quick_create_person(tree_id, display_name="AnaSolitaria")
    ).person
    beto = (
        await svc.quick_create_person(tree_id, display_name="BetoAislado")
    ).person
    assert await processor.process_pending() == 2

    ana_doc = await store.get_document(tree_id, ana.id)
    assert ana_doc is not None
    assert "BetoAislado" not in ana_doc.content

    link = await svc.create_link(
        tree_id, kind="partner", person_id=ana.id, other_person_id=beto.id
    )
    assert await processor.process_pending() == 1
    ana_doc = await store.get_document(tree_id, ana.id)
    beto_doc = await store.get_document(tree_id, beto.id)
    assert ana_doc is not None and "BetoAislado" in ana_doc.content
    assert beto_doc is not None and "AnaSolitaria" in beto_doc.content

    await svc.delete_link(tree_id, link.link.id)
    assert await processor.process_pending() == 1
    ana_doc = await store.get_document(tree_id, ana.id)
    beto_doc = await store.get_document(tree_id, beto.id)
    assert ana_doc is not None and "BetoAislado" not in ana_doc.content
    assert beto_doc is not None and "AnaSolitaria" not in beto_doc.content


async def test_processor_links_delete_and_undo_reindex_affected_people(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    processor = db.outbox_processor
    store = db.vector_store
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    ana = (await svc.quick_create_person(tree_id, display_name="Ana")).person
    beto = (await svc.quick_create_person(tree_id, display_name="Beto")).person
    link = await svc.create_link(
        tree_id, kind="partner", person_id=ana.id, other_person_id=beto.id
    )
    deleted = await svc.delete_person(beto.id)
    assert await processor.process_pending() == 4
    assert await store.get_document(tree_id, beto.id) is None
    ana_doc = await store.get_document(tree_id, ana.id)
    assert ana_doc is not None and "Beto" not in ana_doc.content

    await svc.undo(tree_id, deleted.undo_token)
    assert await processor.process_pending() == 1
    beto_doc = await store.get_document(tree_id, beto.id)
    ana_doc = await store.get_document(tree_id, ana.id)
    assert beto_doc is not None
    assert ana_doc is not None and "Beto" in ana_doc.content

    await svc.delete_link(tree_id, link.link.id)
    assert await processor.process_pending() == 1
    assert await store.get_document(tree_id, beto.id) is not None


async def test_processor_reindex_tree_import_restore_and_empty_tree(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    processor = db.outbox_processor
    store = db.vector_store
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    gedcom = (_FIXTURES / "familia_55.ged").read_text(encoding="utf-8")
    imported = await db.gedcom_service.import_gedcom(
        tree_id, gedcom=gedcom, filename="familia_55.ged", mode="replace"
    )
    assert await processor.process_pending() == 1
    view = await svc.get_subgraph(tree_id)
    assert await store.count_documents(tree_id) == len(view.persons)
    assert imported.imported_persons == len(view.persons)
    juan = next(p for p in view.persons if p.display_name == "Juan Pérez")
    juan_doc = await store.get_document(tree_id, juan.id)
    assert juan_doc is not None
    assert "Fundador de la familia" in juan_doc.content

    snapshot = await db.snapshot_service.create_snapshot(tree_id)
    extra = (
        await svc.quick_create_person(tree_id, display_name="Extra")
    ).person
    assert await processor.process_pending() == 1
    assert await store.get_document(tree_id, extra.id) is not None
    await db.snapshot_service.restore_snapshot(tree_id, snapshot.id)
    assert await processor.process_pending() == 1
    assert await store.get_document(tree_id, extra.id) is None
    restored_view = await svc.get_subgraph(tree_id)
    assert await store.count_documents(tree_id) == len(restored_view.persons)

    empty_tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    empty_person = (
        await svc.quick_create_person(empty_tree_id, display_name="Única")
    ).person
    assert await processor.reindex_tree(empty_tree_id) == 1
    assert await store.get_document(empty_tree_id, empty_person.id) is not None
    await svc.delete_person(empty_person.id)
    assert await processor.reindex_tree(empty_tree_id) == 0
    assert await store.count_documents(empty_tree_id) == 0


async def test_processor_merge_event_reindexes_primary_and_deletes_secondary(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    processor = db.outbox_processor
    store = db.vector_store
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    primary = (
        await svc.quick_create_person(tree_id, display_name="Principal")
    ).person
    secondary = (
        await svc.quick_create_person(tree_id, display_name="Secundaria")
    ).person
    assert await processor.process_pending() == 2
    assert await store.get_document(tree_id, secondary.id) is not None

    async with db.session_factory() as session:
        repository = SqlAlchemyOutboxRepository(session)
        await repository.append(
            GraphEvent.create(
                tree_id,
                GraphEventType.PERSONS_MERGED,
                {
                    "primary_person_id": str(primary.id),
                    "secondary_person_id": str(secondary.id),
                },
            )
        )
        await session.commit()

    assert await processor.process_pending() == 1
    assert await store.get_document(tree_id, secondary.id) is None
    assert await store.get_document(tree_id, primary.id) is not None
    assert await store.count_documents(tree_id) == 1


async def test_failed_event_increments_attempts_and_retries(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    flaky = _FlakyEmbedding(db.embedding_provider, failures=1)
    processor = OutboxProcessor(
        db.session_factory,
        svc,
        flaky,
        db.vector_store,
        Settings(_env_file=None, env="test"),
    )
    tree = (await svc.create_tree()).tree
    root = (await svc.get_subgraph(tree.id)).persons[0]

    assert await processor.process_pending() == 0
    async with db.session_factory() as session:
        row = await session.scalar(
            select(OutboxEventModel).where(OutboxEventModel.tree_id == tree.id)
        )
        assert row is not None
        assert row.processed_at is None
        assert row.attempts == 1
        assert row.last_error is not None
        assert "embedding service unavailable" in row.last_error
    assert await db.vector_store.get_document(tree.id, root.id) is None

    assert await processor.process_pending() == 1
    async with db.session_factory() as session:
        row = await session.scalar(
            select(OutboxEventModel).where(OutboxEventModel.tree_id == tree.id)
        )
        assert row is not None
        assert row.processed_at is not None
        assert row.attempts == 1
        assert row.last_error is None
    assert await db.vector_store.get_document(tree.id, root.id) is not None


async def test_failure_does_not_block_other_events_in_batch(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    flaky = _FlakyEmbedding(db.embedding_provider, failures=1)
    processor = OutboxProcessor(
        db.session_factory,
        svc,
        flaky,
        db.vector_store,
        Settings(_env_file=None, env="test"),
    )
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    first = (await svc.quick_create_person(tree_id, display_name="Uno")).person
    second = (await svc.quick_create_person(tree_id, display_name="Dos")).person

    assert await processor.process_pending() == 1
    assert await db.vector_store.get_document(tree_id, first.id) is None
    assert await db.vector_store.get_document(tree_id, second.id) is not None
    assert await processor.process_pending() == 1
    assert await db.vector_store.get_document(tree_id, first.id) is not None
    assert await processor.process_pending(limit=0) == 0
