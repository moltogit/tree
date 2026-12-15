"""Integration tests for semantic resolution and reversible atomic merge (W3-M3)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from tests.contract.http_helpers import get as http_get
from tests.contract.http_helpers import post as http_post
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain import (
    ConflictError,
    FuzzyDate,
    Gender,
    NotFoundError,
    Point,
    TreeMismatchError,
    ValidationError,
)
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.models import (
    OutboxEventModel,
    PersonModel,
    SnapshotModel,
    UndoEntryModel,
)
from tree_app.infrastructure.http import create_app

if TYPE_CHECKING:
    from tree_app.infrastructure.db.wiring import DatabaseResources


@dataclass(frozen=True, slots=True)
class DuplicateFamily:
    tree_id: UUID
    jose_primary: UUID
    jose_secondary: UUID
    marta: UUID
    carlos: UUID
    lucia: UUID
    roberto: UUID


async def _build_duplicate_family(
    db: DatabaseResources, *, process: bool = True
) -> DuplicateFamily:
    svc = db.tree_service
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    jose_primary = (
        await svc.quick_create_person(tree_id, display_name="José Pérez")
    ).person
    jose_secondary = (
        await svc.quick_create_person(tree_id, display_name="Jose Perez")
    ).person
    marta = (
        await svc.quick_create_person(tree_id, display_name="Marta Gómez")
    ).person
    carlos = (
        await svc.quick_create_person(tree_id, display_name="Carlos Díaz")
    ).person
    lucia = (
        await svc.quick_create_person(tree_id, display_name="Lucía Pérez")
    ).person
    roberto = (
        await svc.quick_create_person(tree_id, display_name="Roberto Sosa")
    ).person

    await svc.update_person(
        jose_primary.id,
        {
            "gender": Gender.MALE,
            "birth_date": FuzzyDate.parse("1950-05-10"),
            "notes": "Relojero en Rosario",
            "position": Point(10.0, 20.0),
        },
    )
    await svc.update_person(
        jose_secondary.id,
        {
            "birth_date": FuzzyDate.parse("1950-05-10"),
            "death_date": FuzzyDate.parse("2015"),
            "birth_place": "Rosario",
            "death_place": "Santa Fe",
            "notes": "Vivió en Rosario",
        },
    )
    await svc.update_person(
        marta.id,
        {
            "gender": Gender.FEMALE,
            "birth_date": FuzzyDate.parse("1952-08-01"),
        },
    )
    await svc.update_person(
        carlos.id,
        {
            "gender": Gender.MALE,
            "birth_date": FuzzyDate.parse("1948-01-15"),
        },
    )
    await svc.update_person(
        lucia.id,
        {
            "gender": Gender.FEMALE,
            "birth_date": FuzzyDate.parse("1975-03-20"),
        },
    )
    await svc.update_person(
        roberto.id,
        {
            "gender": Gender.MALE,
            "birth_date": FuzzyDate.parse("1930-11-05"),
            "notes": "Tío lejano",
        },
    )

    await svc.create_link(
        tree_id, kind="partner", person_id=jose_primary.id, other_person_id=marta.id
    )
    await svc.create_link(
        tree_id, kind="parent_child", person_id=jose_primary.id, other_person_id=lucia.id
    )
    await svc.create_link(
        tree_id, kind="partner", person_id=jose_secondary.id, other_person_id=marta.id
    )
    await svc.create_link(
        tree_id, kind="parent_child", person_id=jose_secondary.id, other_person_id=lucia.id
    )
    await svc.create_link(
        tree_id, kind="partner", person_id=jose_secondary.id, other_person_id=carlos.id
    )
    await svc.create_link(
        tree_id, kind="parent_child", person_id=roberto.id, other_person_id=carlos.id
    )

    if process:
        await db.outbox_processor.process_pending(limit=100)
    return DuplicateFamily(
        tree_id=tree_id,
        jose_primary=jose_primary.id,
        jose_secondary=jose_secondary.id,
        marta=marta.id,
        carlos=carlos.id,
        lucia=lucia.id,
        roberto=roberto.id,
    )


def _assert_union_invariants(unions: list[Any]) -> None:
    for union in unions:
        assert len(union.partners) <= 2
        assert len(union.partners) == len(set(union.partners))
        assert len(union.children) == len(set(union.children))
        assert not (set(union.partners) & set(union.children))


async def _count(db: DatabaseResources, statement: Any) -> int:
    async with db.session_factory() as session:
        value = await session.scalar(statement)
    return int(value or 0)


async def test_candidates_find_duplicates_with_explainable_high_score(
    db: DatabaseResources,
) -> None:
    family = await _build_duplicate_family(db)
    svc = db.tree_service
    resolution = db.resolution_service

    embeddings = await db.vector_store.list_document_embeddings(family.tree_id)
    assert family.jose_primary in embeddings
    assert family.jose_secondary in embeddings

    candidates = await resolution.list_candidates(
        family.tree_id, threshold=0.75, limit=20
    )
    pair = next(
        candidate
        for candidate in candidates
        if {candidate.person_a.id, candidate.person_b.id}
        == {family.jose_primary, family.jose_secondary}
    )
    assert pair.score >= 0.90
    assert pair.confidence == "high"
    assert "name_similarity" in pair.reasons
    assert "same_birth_date" in pair.reasons
    assert len(pair.reasons) >= 2
    assert pair.candidate_id == (
        f"{min(family.jose_primary, family.jose_secondary, key=str)}:"
        f"{max(family.jose_primary, family.jose_secondary, key=str)}"
    )
    assert str(pair.person_a.id) < str(pair.person_b.id)
    for candidate in candidates:
        assert candidate.person_a.id != candidate.person_b.id
        assert candidate.person_a.id != family.roberto
        assert candidate.person_b.id != family.roberto

    strict = await resolution.list_candidates(
        family.tree_id, threshold=0.999, limit=20
    )
    assert all(
        {candidate.person_a.id, candidate.person_b.id}
        != {family.jose_primary, family.jose_secondary}
        for candidate in strict
    )
    limited = await resolution.list_candidates(
        family.tree_id, threshold=0.75, limit=1
    )
    assert len(limited) <= 1
    assert all(candidate.score >= 0.75 for candidate in candidates)

    with pytest.raises(ValidationError):
        await resolution.list_candidates(family.tree_id, threshold=1.5)
    with pytest.raises(ValidationError):
        await resolution.list_candidates(family.tree_id, limit=0)
    with pytest.raises(NotFoundError):
        await resolution.list_candidates(uuid4())

    # Unrelated-and-conflicting records are not candidates at threshold zero either.
    wide = await resolution.list_candidates(
        family.tree_id, threshold=0.0, limit=100
    )
    assert all(candidate.score > 0.0 for candidate in wide)
    assert all(
        "conflicting_birth_date" not in candidate.reasons for candidate in wide
    )
    # Basic sanity to avoid unused import warnings and verify active persons.
    view = await svc.get_subgraph(family.tree_id)
    assert len(view.persons) == 6


async def test_merge_atomic_dry_run_snapshot_outbox_vector_and_exact_undo(
    db: DatabaseResources,
) -> None:
    family = await _build_duplicate_family(db)
    svc = db.tree_service
    resolution = db.resolution_service
    before = await svc.get_subgraph(family.tree_id)
    before_primary = next(
        person for person in before.persons if person.id == family.jose_primary
    )
    before_secondary = next(
        person for person in before.persons if person.id == family.jose_secondary
    )
    before_unions = {union.id: union for union in before.unions}

    outbox_before = await _count(db, select(func.count()).select_from(OutboxEventModel))
    undo_before = await _count(
        db,
        select(func.count()).select_from(UndoEntryModel).where(
            UndoEntryModel.action == "merge_persons"
        ),
    )
    snapshot_before = await _count(
        db,
        select(func.count()).select_from(SnapshotModel).where(
            SnapshotModel.tree_id == family.tree_id
        ),
    )

    dry = await resolution.merge_persons(
        family.tree_id, family.jose_primary, family.jose_secondary, dry_run=True
    )
    assert dry.dry_run is True
    assert dry.snapshot_id is None
    assert dry.undo_token is None
    assert dry.moved_links > 0
    assert dry.primary_person.birth_place == "Rosario"
    assert dry.primary_person.death_place == "Santa Fe"
    assert dry.primary_person.notes == "Relojero en Rosario\n\nVivió en Rosario"
    after_dry = await svc.get_subgraph(family.tree_id)
    assert after_dry == before
    assert await _count(db, select(func.count()).select_from(OutboxEventModel)) == outbox_before
    assert (
        await _count(
            db,
            select(func.count()).select_from(UndoEntryModel).where(
                UndoEntryModel.action == "merge_persons"
            ),
        )
        == undo_before
    )
    assert (
        await _count(
            db,
            select(func.count()).select_from(SnapshotModel).where(
                SnapshotModel.tree_id == family.tree_id
            ),
        )
        == snapshot_before
    )

    merged = await resolution.merge_persons(
        family.tree_id, family.jose_primary, family.jose_secondary
    )
    assert merged.dry_run is False
    assert merged.snapshot_id is not None
    assert merged.undo_token is not None
    assert merged.secondary_person_id == family.jose_secondary
    assert merged.moved_links == dry.moved_links
    assert merged.moved_links >= 2
    assert merged.primary_person.id == family.jose_primary
    assert merged.primary_person.display_name == "José Pérez"
    assert merged.primary_person.gender is Gender.MALE
    assert merged.primary_person.birth_date == FuzzyDate.parse("1950-05-10")
    assert merged.primary_person.death_date == FuzzyDate.parse("2015")
    assert merged.primary_person.birth_place == "Rosario"
    assert merged.primary_person.death_place == "Santa Fe"
    assert merged.primary_person.position == Point(10.0, 20.0)
    assert merged.primary_person.notes == "Relojero en Rosario\n\nVivió en Rosario"

    after = await svc.get_subgraph(family.tree_id)
    assert family.jose_secondary not in {person.id for person in after.persons}
    _assert_union_invariants(after.unions)
    assert all(
        family.jose_secondary not in union.partners
        and family.jose_secondary not in union.children
        for union in after.unions
    )
    marta_unions = [
        union
        for union in after.unions
        if {family.jose_primary, family.marta} == set(union.partners)
    ]
    assert len(marta_unions) == 1
    assert marta_unions[0].children == [family.lucia]
    carlos_unions = [
        union
        for union in after.unions
        if {family.jose_primary, family.carlos} == set(union.partners)
    ]
    assert len(carlos_unions) == 1
    roberto_unions = [
        union for union in after.unions if union.partners == [family.roberto]
    ]
    assert len(roberto_unions) == 1
    assert roberto_unions[0].children == [family.carlos]

    async with db.session_factory() as session:
        secondary_row = await session.scalar(
            select(PersonModel).where(PersonModel.id == family.jose_secondary)
        )
        assert secondary_row is not None
        assert secondary_row.is_deleted is True
        assert secondary_row.deleted_at is not None
        merge_events = (
            await session.scalars(
                select(OutboxEventModel).where(
                    OutboxEventModel.tree_id == family.tree_id,
                    OutboxEventModel.type == "persons.merged",
                )
            )
        ).all()
        assert len(merge_events) == 1
        assert merge_events[0].payload == {
            "primary_person_id": str(family.jose_primary),
            "secondary_person_id": str(family.jose_secondary),
            "person_ids": [str(family.jose_primary), str(family.jose_secondary)],
        }

    snapshots = await db.snapshot_service.list_snapshots(family.tree_id)
    assert any(
        snapshot.id == merged.snapshot_id
        and snapshot.reason == "merge_persons"
        and snapshot.label == "Antes de fusionar personas"
        for snapshot in snapshots
    )

    processed = await db.outbox_processor.process_pending(limit=100)
    assert processed >= 1
    primary_doc = await db.vector_store.get_document(
        family.tree_id, family.jose_primary
    )
    assert primary_doc is not None
    assert "Rosario" in primary_doc.content
    assert "Vivió en Rosario" in primary_doc.content
    assert "Nombre: José Pérez" in primary_doc.content
    assert (
        await db.vector_store.get_document(family.tree_id, family.jose_secondary)
        is None
    )

    undone = await svc.undo(family.tree_id, merged.undo_token)
    assert undone.action == "merge_persons"
    restored = await svc.get_subgraph(family.tree_id)
    restored_primary = next(
        person for person in restored.persons if person.id == family.jose_primary
    )
    restored_secondary = next(
        person for person in restored.persons if person.id == family.jose_secondary
    )
    assert restored_primary == before_primary
    assert restored_secondary == before_secondary
    restored_unions = {union.id: union for union in restored.unions}
    assert restored_unions == before_unions
    assert restored == before
    async with db.session_factory() as session:
        secondary_row = await session.scalar(
            select(PersonModel).where(PersonModel.id == family.jose_secondary)
        )
        assert secondary_row is not None
        assert secondary_row.is_deleted is False
        assert secondary_row.deleted_at is None

    assert await db.outbox_processor.process_pending(limit=100) == 2
    restored_primary_doc = await db.vector_store.get_document(
        family.tree_id, family.jose_primary
    )
    restored_secondary_doc = await db.vector_store.get_document(
        family.tree_id, family.jose_secondary
    )
    assert restored_primary_doc is not None
    assert "Vivió en Rosario" not in restored_primary_doc.content
    assert restored_secondary_doc is not None
    assert "Vivió en Rosario" in restored_secondary_doc.content


async def test_merge_validation_cycle_rollback_and_cross_tree(
    db: DatabaseResources,
) -> None:
    family = await _build_duplicate_family(db)
    resolution = db.resolution_service
    svc = db.tree_service

    with pytest.raises(ValidationError) as same:
        await resolution.merge_persons(
            family.tree_id, family.jose_primary, family.jose_primary
        )
    assert same.value.code == "same_person"

    with pytest.raises(NotFoundError):
        await resolution.merge_persons(
            family.tree_id, family.jose_primary, uuid4()
        )
    with pytest.raises(NotFoundError):
        await resolution.merge_persons(
            uuid4(), family.jose_primary, family.jose_secondary
        )

    foreign_tree = (await svc.create_tree(create_root_person=False)).tree.id
    foreign = (
        await svc.quick_create_person(foreign_tree, display_name="Ajeno")
    ).person
    with pytest.raises(TreeMismatchError):
        await resolution.merge_persons(
            family.tree_id, family.jose_primary, foreign.id
        )
    with pytest.raises(Exception) as mismatch:
        await svc.merge_persons(
            family.tree_id, family.jose_primary, foreign.id
        )
    assert getattr(mismatch.value, "code", None) == "tree_mismatch"

    # Build a graph where replacing secondary with primary creates a cycle:
    # secondary -> middle -> primary, then merge primary into secondary.
    cycle_tree = (await svc.create_tree(create_root_person=False)).tree.id
    abuela = (
        await svc.quick_create_person(cycle_tree, display_name="Abuela")
    ).person
    madre = (
        await svc.quick_create_person(cycle_tree, display_name="Madre")
    ).person
    hijo = (
        await svc.quick_create_person(cycle_tree, display_name="Hijo")
    ).person
    await svc.update_person(abuela.id, {"birth_date": FuzzyDate.parse("1900")})
    await svc.update_person(madre.id, {"birth_date": FuzzyDate.parse("1930")})
    await svc.update_person(hijo.id, {"birth_date": FuzzyDate.parse("1960")})
    await svc.create_link(
        cycle_tree, kind="parent_child", person_id=abuela.id, other_person_id=madre.id
    )
    await svc.create_link(
        cycle_tree, kind="parent_child", person_id=madre.id, other_person_id=hijo.id
    )
    await db.outbox_processor.process_pending(limit=100)
    before_cycle = await svc.get_subgraph(cycle_tree)

    with pytest.raises(ConflictError) as cycle:
        await resolution.merge_persons(cycle_tree, hijo.id, abuela.id)
    assert cycle.value.code == "merge_cycle"

    after_cycle = await svc.get_subgraph(cycle_tree)
    assert after_cycle == before_cycle
    async with db.session_factory() as session:
        merge_events = (
            await session.scalars(
                select(OutboxEventModel).where(
                    OutboxEventModel.tree_id == cycle_tree,
                    OutboxEventModel.type == "persons.merged",
                )
            )
        ).all()
        assert merge_events == []
        merge_undos = (
            await session.scalars(
                select(UndoEntryModel).where(
                    UndoEntryModel.tree_id == cycle_tree,
                    UndoEntryModel.action == "merge_persons",
                )
            )
        ).all()
        assert merge_undos == []
    # Snapshot taken before the failed operation is allowed to remain as safety.
    snapshots = await db.snapshot_service.list_snapshots(cycle_tree)
    assert any(snapshot.reason == "merge_persons" for snapshot in snapshots)


async def test_http_resolution_endpoints_with_real_database(
    db: DatabaseResources,
) -> None:
    family = await _build_duplicate_family(db)
    app = create_app(
        settings=Settings(_env_file=None, database_url="", env="test"),
        readiness_service=ReadinessService([]),
        tree_service=db.tree_service,
        snapshot_service=db.snapshot_service,
        resolution_service=db.resolution_service,
    )

    candidates = await http_get(
        app,
        f"/api/v1/trees/{family.tree_id}/resolution/candidates",
        params={"threshold": 0.75, "limit": 10},
    )
    assert candidates.status_code == 200
    body = candidates.json()
    assert any(
        {item["person_a"]["id"], item["person_b"]["id"]}
        == {str(family.jose_primary), str(family.jose_secondary)}
        for item in body["candidates"]
    )

    bad_query = await http_get(
        app,
        f"/api/v1/trees/{family.tree_id}/resolution/candidates",
        params={"threshold": 2},
    )
    assert bad_query.status_code == 422
    assert bad_query.headers["content-type"].startswith("application/problem+json")

    dry = await http_post(
        app,
        f"/api/v1/trees/{family.tree_id}/resolution/merge",
        json={
            "primary_person_id": str(family.jose_primary),
            "secondary_person_id": str(family.jose_secondary),
            "dry_run": True,
        },
    )
    assert dry.status_code == 200
    assert dry.json()["dry_run"] is True
    assert dry.json()["snapshot_id"] is None

    same = await http_post(
        app,
        f"/api/v1/trees/{family.tree_id}/resolution/merge",
        json={
            "primary_person_id": str(family.jose_primary),
            "secondary_person_id": str(family.jose_primary),
        },
    )
    assert same.status_code == 422
    assert same.json()["code"] == "same_person"
    assert same.headers["content-type"].startswith("application/problem+json")

    missing = await http_post(
        app,
        f"/api/v1/trees/{family.tree_id}/resolution/merge",
        json={
            "primary_person_id": str(family.jose_primary),
            "secondary_person_id": str(uuid4()),
        },
    )
    assert missing.status_code == 404
    assert missing.headers["content-type"].startswith("application/problem+json")

    merged = await http_post(
        app,
        f"/api/v1/trees/{family.tree_id}/resolution/merge",
        json={
            "primary_person_id": str(family.jose_primary),
            "secondary_person_id": str(family.jose_secondary),
        },
    )
    assert merged.status_code == 200
    merge_body = merged.json()
    assert merge_body["primary_person"]["notes"] == (
        "Relojero en Rosario\n\nVivió en Rosario"
    )
    assert merge_body["secondary_person_id"] == str(family.jose_secondary)
    assert merge_body["snapshot_id"] is not None
    assert merge_body["undo_token"]

    undone = await http_post(
        app,
        f"/api/v1/trees/{family.tree_id}/undo/{merge_body['undo_token']}",
    )
    assert undone.status_code == 200
    assert undone.json() == {
        "undone": True,
        "action": "merge_persons",
        "tree_id": str(family.tree_id),
    }
    restored = await db.tree_service.get_subgraph(family.tree_id)
    assert {family.jose_primary, family.jose_secondary} <= {
        person.id for person in restored.persons
    }
