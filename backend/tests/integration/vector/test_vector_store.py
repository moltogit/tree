"""Integration tests for PgVectorStore against real PostgreSQL + pgvector."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID, uuid4

if TYPE_CHECKING:
    from tree_app.infrastructure.db.wiring import DatabaseResources


async def test_pgvector_store_upsert_search_get_delete_and_isolation(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    store = db.vector_store
    provider = db.embedding_provider
    tree = (await svc.create_tree(create_root_person=False)).tree
    other_tree = (await svc.create_tree(create_root_person=False)).tree
    ana = (
        await svc.quick_create_person(tree.id, display_name="Ana")
    ).person
    beto = (
        await svc.quick_create_person(tree.id, display_name="Beto")
    ).person
    foreign = (
        await svc.quick_create_person(other_tree.id, display_name="Otra")
    ).person

    ana_content = (
        "Nombre: Ana\n"
        "Notas: paleontologa descubrio fosiles jurasicos en la patagonia"
    )
    beto_content = (
        "Nombre: Beto\nNotas: contador publico especialista en impuestos"
    )
    ana_embedding = await provider.embed_query(ana_content)
    beto_embedding = await provider.embed_query(beto_content)

    ana_doc_id = await store.upsert_document(
        tree.id,
        ana.id,
        ana_content,
        ana_embedding,
        metadata={"name": "Ana", "birth_year": 1940},
    )
    assert isinstance(ana_doc_id, UUID)
    beto_doc_id = await store.upsert_document(
        tree.id,
        beto.id,
        beto_content,
        beto_embedding,
        metadata={"name": "Beto"},
    )
    foreign_id = await store.upsert_document(
        other_tree.id,
        foreign.id,
        ana_content,
        ana_embedding,
        metadata={"name": "Otra"},
    )
    assert foreign_id != ana_doc_id
    assert await store.count_documents(tree.id) == 2
    assert await store.count_documents(other_tree.id) == 1

    document = await store.get_document(tree.id, ana.id)
    assert document is not None
    assert document.id == ana_doc_id
    assert document.doc_type == "person_context"
    assert document.content == ana_content
    assert document.metadata == {"name": "Ana", "birth_year": 1940}
    assert await store.get_document(tree.id, foreign.id) is None
    assert (
        await store.get_document(tree.id, ana.id, doc_type="missing")
        is None
    )

    updated_content = (
        "Nombre: Ana\nNotas: paleontologa y escritora de novelas historicas"
    )
    updated_embedding = await provider.embed_query(updated_content)
    updated_id = await store.upsert_document(
        tree.id,
        ana.id,
        updated_content,
        updated_embedding,
        metadata={"name": "Ana", "updated": True},
    )
    assert updated_id == ana_doc_id
    assert await store.count_documents(tree.id) == 2
    updated_doc = await store.get_document(tree.id, ana.id)
    assert updated_doc is not None
    assert updated_doc.content == updated_content
    assert updated_doc.metadata == {"name": "Ana", "updated": True}

    query_embedding = await provider.embed_query(
        "paleontologa novelas historicas"
    )
    results = await store.search_similar(
        tree.id, query_embedding, limit=5
    )
    assert [result.person_id for result in results] == [ana.id, beto.id]
    assert results[0].document_id == ana_doc_id
    assert results[0].tree_id == tree.id
    assert results[0].metadata == {"name": "Ana", "updated": True}
    assert -1.0 <= results[0].score <= 1.0
    assert results[0].score > results[1].score

    filtered = await store.search_similar(
        tree.id,
        await provider.embed_query(updated_content),
        limit=5,
        min_score=0.95,
    )
    assert [result.person_id for result in filtered] == [ana.id]
    assert all(result.score >= 0.95 for result in filtered)

    limited = await store.search_similar(tree.id, query_embedding, limit=1)
    assert [result.person_id for result in limited] == [ana.id]
    assert await store.search_similar(tree.id, query_embedding, limit=0) == []
    assert await store.search_similar(other_tree.id, query_embedding) != []
    assert await store.search_similar(
        uuid4(), query_embedding
    ) == []

    other_doc_id = await store.upsert_document(
        tree.id,
        ana.id,
        "Otro tipo de documento",
        ana_embedding,
        doc_type="person_summary",
    )
    assert other_doc_id != ana_doc_id
    other_doc = await store.get_document(
        tree.id, ana.id, doc_type="person_summary"
    )
    assert other_doc is not None
    assert other_doc.doc_type == "person_summary"
    assert await store.delete_document(
        tree.id, ana.id, doc_type="person_summary"
    )
    assert await store.get_document(
        tree.id, ana.id, doc_type="person_summary"
    ) is None

    assert await store.delete_document(tree.id, ana.id) is True
    assert await store.delete_document(tree.id, ana.id) is False
    assert await store.count_documents(tree.id) == 1

    assert await store.delete_missing(tree.id, {beto.id}) == 0
    assert await store.delete_missing(tree.id, set()) == 1
    assert await store.count_documents(tree.id) == 0
    assert beto_doc_id != ana_doc_id
