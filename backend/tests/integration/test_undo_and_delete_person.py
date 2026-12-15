from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update

from tree_app.application.link_ids import (
    make_parent_child_link_id,
    make_partner_link_id,
)
from tree_app.domain import (
    ConflictError,
    FuzzyDate,
    Gender,
    NotFoundError,
    Point,
    TreeMismatchError,
)
from tree_app.infrastructure.db.models import PersonModel, UndoEntryModel

if TYPE_CHECKING:
    from tree_app.application.services.graph_service import TreeService
    from tree_app.infrastructure.db.wiring import DatabaseResources


def service(db: DatabaseResources) -> TreeService:
    return db.tree_service


async def test_delete_person_soft_deletes_removes_memberships_and_undo(
    db: DatabaseResources,
) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    a = (await svc.quick_create_person(tree_id, display_name="Ana")).person
    b = (await svc.quick_create_person(tree_id, display_name="Beto")).person
    c = (await svc.quick_create_person(tree_id, display_name="Carla")).person
    await svc.update_person(
        a.id,
        {
            "gender": Gender.FEMALE,
            "birth_date": FuzzyDate.parse("BET 1940 AND 1945"),
            "death_date": FuzzyDate.parse("ABT 2000"),
            "birth_place": "Rosario",
            "death_place": "Santa Fe",
            "notes": "Notas",
            "position": Point(4.0, 8.0),
        },
    )
    partner = await svc.create_link(
        tree_id, kind="partner", person_id=a.id, other_person_id=b.id
    )
    assert partner.union is not None
    await svc.create_link(
        tree_id, kind="parent_child", person_id=a.id, other_person_id=c.id
    )
    before = await svc.get_subgraph(tree_id)
    before_person = next(p for p in before.persons if p.id == a.id)
    before_union = next(u for u in before.unions if u.id == partner.union.id)
    before_links = {link.id for link in before.links}
    assert len(before_links) == 3

    deleted = await svc.delete_person(a.id)
    assert deleted.deleted_person_id == a.id
    with pytest.raises(NotFoundError):
        await svc.get_person(a.id)
    after = await svc.get_subgraph(tree_id)
    assert a.id not in {p.id for p in after.persons}
    assert {p.id for p in after.persons} == {b.id, c.id}
    assert len(after.unions) == 1
    assert after.unions[0].partners == [b.id]
    assert after.unions[0].children == [c.id]
    assert [link.id for link in after.links] == [
        make_parent_child_link_id(after.unions[0].id, b.id, c.id)
    ]

    async with db.session_factory() as session:
        row = await session.scalar(select(PersonModel).where(PersonModel.id == a.id))
        assert row is not None
        assert row.is_deleted is True
        assert row.deleted_at is not None

    undo = await svc.undo(tree_id, deleted.undo_token)
    assert undo.action == "delete_person"
    restored = await svc.get_subgraph(tree_id)
    assert next(p for p in restored.persons if p.id == a.id) == before_person
    assert next(u for u in restored.unions if u.id == partner.union.id) == before_union
    assert {link.id for link in restored.links} == before_links
    async with db.session_factory() as session:
        row = await session.scalar(select(PersonModel).where(PersonModel.id == a.id))
        assert row is not None
        assert row.is_deleted is False
        assert row.deleted_at is None


async def test_delete_person_prunes_empty_unions_and_restores_exact(
    db: DatabaseResources,
) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    solo = (await svc.quick_create_person(tree_id, display_name="Solo")).person
    await svc.update_person(
        solo.id,
        {"birth_date": FuzzyDate.parse("1950"), "position": Point(1.0, 1.0)},
    )
    child = (await svc.quick_create_person(tree_id, display_name="Hijo")).person
    link = await svc.create_link(
        tree_id,
        kind="parent_child",
        person_id=solo.id,
        other_person_id=child.id,
    )
    assert link.union is not None
    before = await svc.get_subgraph(tree_id)
    before_person = next(p for p in before.persons if p.id == solo.id)
    before_union = next(u for u in before.unions if u.id == link.union.id)

    deleted = await svc.delete_person(solo.id)
    after = await svc.get_subgraph(tree_id)
    assert [p.id for p in after.persons] == [child.id]
    assert after.unions == []
    assert after.links == []

    await svc.undo(tree_id, deleted.undo_token)
    restored = await svc.get_subgraph(tree_id)
    assert next(p for p in restored.persons if p.id == solo.id) == before_person
    assert next(u for u in restored.unions if u.id == link.union.id) == before_union
    assert make_parent_child_link_id(
        link.union.id, solo.id, child.id
    ) in {link.id for link in restored.links}


async def test_delete_person_keeps_partner_union_and_child_only_removal(
    db: DatabaseResources,
) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    a = (await svc.quick_create_person(tree_id, display_name="A")).person
    b = (await svc.quick_create_person(tree_id, display_name="B")).person
    partner = await svc.create_link(
        tree_id, kind="partner", person_id=a.id, other_person_id=b.id
    )
    assert partner.union is not None
    deleted = await svc.delete_person(a.id)
    after = await svc.get_subgraph(tree_id)
    assert after.unions == []
    assert after.links == []
    assert [p.id for p in after.persons] == [b.id]
    await svc.undo(tree_id, deleted.undo_token)
    restored = await svc.get_subgraph(tree_id)
    assert len(restored.unions) == 1
    assert restored.unions[0].partners == [a.id, b.id] or set(
        restored.unions[0].partners
    ) == {a.id, b.id}
    assert make_partner_link_id(restored.unions[0].id, a.id, b.id) in {
        link.id for link in restored.links
    }

    # Deleting a child from a two-partner union keeps the partner link.
    c = (await svc.quick_create_person(tree_id, display_name="C")).person
    await svc.create_link(
        tree_id, kind="parent_child", person_id=a.id, other_person_id=c.id
    )
    child_delete = await svc.delete_person(c.id)
    after_child = await svc.get_subgraph(tree_id)
    assert {p.id for p in after_child.persons} == {a.id, b.id}
    assert len(after_child.unions) == 1
    assert after_child.unions[0].children == []
    assert [link.kind for link in after_child.links] == ["partner"]
    await svc.undo(tree_id, child_delete.undo_token)
    restored_child = await svc.get_subgraph(tree_id)
    assert make_parent_child_link_id(
        restored_child.unions[0].id, a.id, c.id
    ) in {link.id for link in restored_child.links}
    assert make_parent_child_link_id(
        restored_child.unions[0].id, b.id, c.id
    ) in {link.id for link in restored_child.links}


async def test_delete_person_not_found_and_standalone_undo(
    db: DatabaseResources,
) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    with pytest.raises(NotFoundError):
        await svc.delete_person(uuid4())
    person = (await svc.quick_create_person(tree_id, display_name="Solo")).person
    deleted = await svc.delete_person(person.id)
    subgraph = await svc.get_subgraph(tree_id)
    assert subgraph.persons == []
    await svc.undo(tree_id, deleted.undo_token)
    assert [p.id for p in (await svc.get_subgraph(tree_id)).persons] == [person.id]


async def test_undo_quick_create_variants(db: DatabaseResources) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    standalone = await svc.quick_create_person(tree_id, display_name="Temp")
    await svc.undo(tree_id, standalone.undo_token)
    async with db.session_factory() as session:
        assert (
            await session.scalar(
                select(PersonModel).where(PersonModel.id == standalone.person.id)
            )
            is None
        )
    with pytest.raises(ConflictError):
        await svc.undo(tree_id, standalone.undo_token)

    parent = (await svc.quick_create_person(tree_id, display_name="P")).person
    child = await svc.quick_create_person(
        tree_id,
        display_name="C",
        relative_to_person_id=parent.id,
        relation_kind="child",
    )
    await svc.undo(tree_id, child.undo_token)
    after_child_undo = await svc.get_subgraph(tree_id)
    assert [p.id for p in after_child_undo.persons] == [parent.id]
    assert after_child_undo.unions == []
    assert after_child_undo.links == []

    # Undo when quick_create modified an existing union restores it exactly.
    await svc.quick_create_person(
        tree_id,
        display_name="C1",
        relative_to_person_id=parent.id,
        relation_kind="child",
    )
    before_partner = await svc.get_subgraph(tree_id)
    before_union = before_partner.unions[0]
    partner = await svc.quick_create_person(
        tree_id,
        display_name="Pareja",
        relative_to_person_id=parent.id,
        relation_kind="partner",
    )
    assert partner.union is not None
    assert partner.union.id == before_union.id
    await svc.undo(tree_id, partner.undo_token)
    restored = await svc.get_subgraph(tree_id)
    assert restored.unions == [before_union]
    assert partner.person.id not in {p.id for p in restored.persons}


async def test_undo_edge_cases_and_expiration(db: DatabaseResources) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    other_tree = await svc.create_tree(create_root_person=False)
    person = await svc.quick_create_person(tree_id, display_name="Ana")

    with pytest.raises(NotFoundError):
        await svc.undo(tree_id, "not-a-token")
    with pytest.raises(NotFoundError):
        await svc.undo(tree_id, str(uuid4()))
    with pytest.raises(TreeMismatchError):
        await svc.undo(other_tree.tree.id, person.undo_token)

    # Expired entries are rejected with a 409-friendly code.
    async with db.session_factory() as session:
        await session.execute(
            update(UndoEntryModel)
            .where(UndoEntryModel.token == UUID(person.undo_token))
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await session.commit()
    with pytest.raises(ConflictError) as excinfo:
        await svc.undo(tree_id, person.undo_token)
    assert excinfo.value.code == "undo_expired"

    fresh = await svc.quick_create_person(tree_id, display_name="Beto")
    await svc.undo(tree_id, fresh.undo_token)
    with pytest.raises(ConflictError) as consumed:
        await svc.undo(tree_id, fresh.undo_token)
    assert consumed.value.code in {"undo_consumed", "undo_expired"}
