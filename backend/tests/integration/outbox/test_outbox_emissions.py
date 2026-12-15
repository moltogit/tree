"""Integration tests for transactional outbox emission from use cases."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from tree_app.application.ports.outbox import GraphEvent, GraphEventType
from tree_app.domain import NotFoundError, ValidationError
from tree_app.domain.value_objects.fuzzy_date import FuzzyDate
from tree_app.infrastructure.db.models import OutboxEventModel
from tree_app.infrastructure.db.repositories import SqlAlchemyOutboxRepository

if TYPE_CHECKING:
    from tree_app.infrastructure.db.wiring import DatabaseResources

_FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "gedcom"


async def _rows(
    db: DatabaseResources, tree_id: UUID
) -> list[OutboxEventModel]:
    async with db.session_factory() as session:
        result = await session.scalars(
            select(OutboxEventModel)
            .where(OutboxEventModel.tree_id == tree_id)
            .order_by(
                OutboxEventModel.occurred_at,
                OutboxEventModel.id,
            )
        )
        return list(result.all())


def _sorted_ids(*values: UUID) -> list[str]:
    return [str(value) for value in sorted(set(values), key=str)]


async def test_create_tree_emits_person_created_for_root(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    no_root = (await svc.create_tree(create_root_person=False)).tree
    assert await _rows(db, no_root.id) == []

    created = await svc.create_tree(name="Con raíz")
    assert created.root_person is not None
    rows = await _rows(db, created.tree.id)
    assert len(rows) == 1
    row = rows[0]
    assert row.type == "person.created"
    assert row.payload == {
        "person_id": str(created.root_person.id),
        "person_ids": [str(created.root_person.id)],
    }
    assert row.processed_at is None
    assert row.attempts == 0
    assert row.last_error is None


async def test_quick_create_emits_affected_union_members(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    ana = (await svc.quick_create_person(tree_id, display_name="Ana")).person
    beto = (await svc.quick_create_person(tree_id, display_name="Beto")).person
    rows = await _rows(db, tree_id)
    assert len(rows) == 2
    assert rows[-1].type == "person.created"
    assert rows[-1].payload["person_id"] == str(beto.id)
    assert rows[-1].payload["person_ids"] == [str(beto.id)]

    link = await svc.create_link(
        tree_id, kind="partner", person_id=ana.id, other_person_id=beto.id
    )
    assert link.union is not None
    child = (
        await svc.quick_create_person(
            tree_id,
            display_name="Carla",
            relative_to_person_id=ana.id,
            relation_kind="child",
        )
    ).person
    rows = await _rows(db, tree_id)
    assert len(rows) == 4
    event = rows[-1]
    assert event.type == "person.created"
    assert event.payload["person_id"] == str(child.id)
    assert event.payload["person_ids"] == _sorted_ids(ana.id, beto.id, child.id)


async def test_update_and_delete_person_payloads(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    ana = (await svc.quick_create_person(tree_id, display_name="Ana")).person
    beto = (await svc.quick_create_person(tree_id, display_name="Beto")).person
    await svc.create_link(
        tree_id, kind="partner", person_id=ana.id, other_person_id=beto.id
    )
    before = len(await _rows(db, tree_id))

    await svc.update_person(
        ana.id,
        {
            "notes": "Nueva nota",
            "birth_date": FuzzyDate.parse("1940"),
        },
    )
    rows = await _rows(db, tree_id)
    assert len(rows) == before + 1
    assert rows[-1].type == "person.updated"
    assert rows[-1].payload == {"person_id": str(ana.id)}

    await svc.delete_person(ana.id)
    rows = await _rows(db, tree_id)
    assert len(rows) == before + 2
    assert rows[-1].type == "person.deleted"
    assert rows[-1].payload["person_id"] == str(ana.id)
    deleted_ids = rows[-1].payload["person_ids"]
    assert isinstance(deleted_ids, list)
    assert set(deleted_ids) == {str(ana.id), str(beto.id)}


async def test_link_and_unlink_emit_events_with_union_members(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    ana = (await svc.quick_create_person(tree_id, display_name="Ana")).person
    beto = (await svc.quick_create_person(tree_id, display_name="Beto")).person
    carla = (await svc.quick_create_person(tree_id, display_name="Carla")).person
    before = len(await _rows(db, tree_id))

    partner = await svc.create_link(
        tree_id, kind="partner", person_id=ana.id, other_person_id=beto.id
    )
    rows = await _rows(db, tree_id)
    assert len(rows) == before + 1
    assert rows[-1].type == "link.created"
    assert rows[-1].payload["link_id"] == partner.link.id
    assert rows[-1].payload["person_ids"] == _sorted_ids(ana.id, beto.id)

    filiation = await svc.create_link(
        tree_id,
        kind="parent_child",
        person_id=ana.id,
        other_person_id=carla.id,
    )
    rows = await _rows(db, tree_id)
    assert rows[-1].type == "link.created"
    assert rows[-1].payload["link_id"] == filiation.link.id
    assert rows[-1].payload["person_ids"] == _sorted_ids(
        ana.id, beto.id, carla.id
    )

    await svc.delete_link(tree_id, filiation.link.id)
    rows = await _rows(db, tree_id)
    assert rows[-1].type == "link.deleted"
    assert rows[-1].payload["link_id"] == filiation.link.id
    assert set(rows[-1].payload["person_ids"]) >= {
        str(ana.id),
        str(beto.id),
        str(carla.id),
    }

    await svc.delete_link(tree_id, partner.link.id)
    rows = await _rows(db, tree_id)
    assert rows[-1].type == "link.deleted"
    assert rows[-1].payload["link_id"] == partner.link.id
    assert rows[-1].payload["person_ids"] == _sorted_ids(ana.id, beto.id)


async def test_undo_emits_reverted_events(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    ana = (await svc.quick_create_person(tree_id, display_name="Ana")).person
    beto = (await svc.quick_create_person(tree_id, display_name="Beto")).person

    quick = await svc.quick_create_person(
        tree_id,
        display_name="Hija",
        relative_to_person_id=ana.id,
        relation_kind="child",
    )
    await svc.undo(tree_id, quick.undo_token)
    rows = await _rows(db, tree_id)
    assert rows[-1].type == "person.deleted"
    assert rows[-1].payload["person_id"] == str(quick.person.id)
    assert str(ana.id) in rows[-1].payload["person_ids"]

    updated = await svc.update_person(ana.id, {"notes": "Editada"})
    await svc.undo(tree_id, updated.undo_token or "")
    rows = await _rows(db, tree_id)
    assert rows[-1].type == "person.updated"
    assert rows[-1].payload == {"person_id": str(ana.id)}

    link = await svc.create_link(
        tree_id, kind="partner", person_id=ana.id, other_person_id=beto.id
    )
    await svc.undo(tree_id, link.undo_token)
    rows = await _rows(db, tree_id)
    assert rows[-1].type == "link.deleted"
    assert rows[-1].payload["link_id"] is None
    assert set(rows[-1].payload["person_ids"]) == {str(ana.id), str(beto.id)}

    restored_link = await svc.create_link(
        tree_id, kind="partner", person_id=ana.id, other_person_id=beto.id
    )
    removed = await svc.delete_link(tree_id, restored_link.link.id)
    await svc.undo(tree_id, removed.undo_token)
    rows = await _rows(db, tree_id)
    assert rows[-1].type == "link.created"
    assert rows[-1].payload["link_id"] is None
    assert set(rows[-1].payload["person_ids"]) == {str(ana.id), str(beto.id)}

    deleted = await svc.delete_person(ana.id)
    await svc.undo(tree_id, deleted.undo_token)
    rows = await _rows(db, tree_id)
    assert rows[-1].type == "person.created"
    assert rows[-1].payload["person_id"] == str(ana.id)
    assert set(rows[-1].payload["person_ids"]) == {str(ana.id), str(beto.id)}


async def test_snapshot_restore_emits_tree_restored_and_failed_restore_does_not(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    ana = (await svc.quick_create_person(tree_id, display_name="Ana")).person
    snapshot = await db.snapshot_service.create_snapshot(tree_id)
    await svc.quick_create_person(tree_id, display_name="Extra")
    before = len(await _rows(db, tree_id))

    await db.snapshot_service.restore_snapshot(tree_id, snapshot.id)
    rows = await _rows(db, tree_id)
    assert len(rows) == before + 1
    assert rows[-1].type == "tree.restored"
    assert rows[-1].payload == {"snapshot_id": str(snapshot.id)}

    with pytest.raises(NotFoundError):
        await db.snapshot_service.restore_snapshot(tree_id, uuid4())
    assert len(await _rows(db, tree_id)) == before + 1
    assert ana.id in {person.id for person in (await svc.get_subgraph(tree_id)).persons}


async def test_gedcom_import_emits_gedcom_imported_event(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    gedcom = (_FIXTURES / "familia_55.ged").read_text(encoding="utf-8")
    before = len(await _rows(db, tree_id))

    result = await db.gedcom_service.import_gedcom(
        tree_id, gedcom=gedcom, filename="familia_55.ged"
    )
    rows = await _rows(db, tree_id)
    assert len(rows) == before + 1
    assert rows[-1].type == "gedcom.imported"
    assert rows[-1].payload == {"snapshot_id": str(result.snapshot_id)}

    with pytest.raises(ValidationError):
        await db.gedcom_service.import_gedcom(
            tree_id, gedcom="0 HEAD\n0 TRLR\n"
        )
    assert len(await _rows(db, tree_id)) == before + 1


async def test_outbox_append_rolls_back_with_transaction(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    tree = (await svc.create_tree()).tree
    root = (await svc.get_subgraph(tree.id)).persons[0]
    before = len(await _rows(db, tree.id))

    async with db.session_factory() as session:
        repository = SqlAlchemyOutboxRepository(session)
        await repository.append(
            GraphEvent.create(
                tree.id,
                GraphEventType.PERSON_UPDATED,
                {"person_id": str(root.id)},
            )
        )
        await session.rollback()

    assert len(await _rows(db, tree.id)) == before
