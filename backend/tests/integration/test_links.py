from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import pytest

from tree_app.application.link_ids import (
    make_parent_child_link_id,
    make_partner_link_id,
)
from tree_app.domain import (
    AncestryCycleError,
    ChronologicalInconsistencyError,
    ConflictError,
    FuzzyDate,
    NotFoundError,
    Person,
    SelfRelationshipError,
    TreeMismatchError,
    ValidationError,
)

if TYPE_CHECKING:
    from tree_app.application.services.graph_service import TreeService
    from tree_app.infrastructure.db.wiring import DatabaseResources


def service(db: DatabaseResources) -> TreeService:
    return db.tree_service


async def _standalone(svc: TreeService, tree_id: UUID, name: str) -> Person:
    return (await svc.quick_create_person(tree_id, display_name=name)).person


async def test_create_link_partner_validation_and_undo(
    db: DatabaseResources,
) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    a = await _standalone(svc, tree_id, "A")
    b = await _standalone(svc, tree_id, "B")
    c = await _standalone(svc, tree_id, "C")

    result = await svc.create_link(
        tree_id, kind="partner", person_id=a.id, other_person_id=b.id
    )
    assert result.union is not None
    assert set(result.union.partners) == {a.id, b.id}
    assert result.union.children == []
    assert result.link.kind == "partner"
    assert {result.link.source_person_id, result.link.target_person_id} == {
        a.id,
        b.id,
    }
    assert result.link.union_id == result.union.id
    assert result.link.id == make_partner_link_id(result.union.id, a.id, b.id)

    with pytest.raises(ConflictError):
        await svc.create_link(
            tree_id, kind="partner", person_id=b.id, other_person_id=a.id
        )
    with pytest.raises(SelfRelationshipError):
        await svc.create_link(
            tree_id, kind="partner", person_id=a.id, other_person_id=a.id
        )
    with pytest.raises(ValidationError):
        await svc.create_link(
            tree_id, kind="siblings", person_id=a.id, other_person_id=b.id
        )
    with pytest.raises(NotFoundError):
        await svc.create_link(
            tree_id, kind="partner", person_id=a.id, other_person_id=uuid4()
        )
    with pytest.raises(NotFoundError):
        await svc.create_link(
            tree_id, kind="partner", person_id=uuid4(), other_person_id=b.id
        )
    with pytest.raises(NotFoundError):
        await svc.create_link(
            uuid4(), kind="partner", person_id=a.id, other_person_id=b.id
        )

    other_tree = await svc.create_tree(create_root_person=False)
    foreign = await _standalone(svc, other_tree.tree.id, "Ajeno")
    with pytest.raises(TreeMismatchError):
        await svc.create_link(
            tree_id, kind="partner", person_id=a.id, other_person_id=foreign.id
        )

    # Multiple marriages are permitted.
    second = await svc.create_link(
        tree_id, kind="partner", person_id=a.id, other_person_id=c.id
    )
    assert second.union is not None
    assert second.union.id != result.union.id

    undo = await svc.undo(tree_id, result.undo_token)
    assert undo.action == "create_link"
    assert undo.tree_id == tree_id
    after_undo = await svc.get_subgraph(tree_id)
    assert result.union.id not in {union.id for union in after_undo.unions}
    assert second.union.id in {union.id for union in after_undo.unions}
    with pytest.raises(ConflictError):
        await svc.undo(tree_id, result.undo_token)


async def test_create_link_parent_child_semantics_and_validation(
    db: DatabaseResources,
) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    parent = await _standalone(svc, tree_id, "Padre")
    child = await _standalone(svc, tree_id, "Hijo")

    result = await svc.create_link(
        tree_id, kind="parent_child", person_id=parent.id, other_person_id=child.id
    )
    assert result.union is not None
    assert result.union.partners == [parent.id]
    assert result.union.children == [child.id]
    assert result.link.kind == "parent_child"
    assert result.link.source_person_id == parent.id
    assert result.link.target_person_id == child.id
    assert result.link.id == make_parent_child_link_id(
        result.union.id, parent.id, child.id
    )

    with pytest.raises(ConflictError):
        await svc.create_link(
            tree_id,
            kind="parent_child",
            person_id=parent.id,
            other_person_id=child.id,
        )
    with pytest.raises(SelfRelationshipError):
        await svc.create_link(
            tree_id,
            kind="parent_child",
            person_id=parent.id,
            other_person_id=parent.id,
        )

    partner = await _standalone(svc, tree_id, "Pareja")
    partner_link = await svc.create_link(
        tree_id, kind="partner", person_id=parent.id, other_person_id=partner.id
    )
    assert partner_link.union is not None
    parent_union_id = partner_link.union.id
    another_child = await _standalone(svc, tree_id, "Hijo2")
    linked = await svc.create_link(
        tree_id,
        kind="parent_child",
        person_id=parent.id,
        other_person_id=another_child.id,
    )
    assert linked.union is not None
    assert linked.union.id == parent_union_id
    assert another_child.id in linked.union.children
    full = await svc.get_subgraph(tree_id)
    link_ids = {link.id for link in full.links}
    assert linked.link.id in link_ids
    assert (
        make_parent_child_link_id(
            parent_union_id, partner.id, another_child.id
        )
        in link_ids
    )
    assert result.link.id in link_ids
    assert (
        make_parent_child_link_id(parent_union_id, parent.id, another_child.id)
        in link_ids
    )

    # Chronology: parent must be at least 10 years older than child.
    young_parent = await _standalone(svc, tree_id, "Joven")
    future_child = await _standalone(svc, tree_id, "Bebe")
    await svc.update_person(
        young_parent.id, {"birth_date": FuzzyDate.parse("2000")}
    )
    await svc.update_person(
        future_child.id, {"birth_date": FuzzyDate.parse("2005")}
    )
    with pytest.raises(ChronologicalInconsistencyError):
        await svc.create_link(
            tree_id,
            kind="parent_child",
            person_id=young_parent.id,
            other_person_id=future_child.id,
        )

    # Parent union selection uses the most recent union.
    poly = await _standalone(svc, tree_id, "Poly")
    p1 = await _standalone(svc, tree_id, "P1")
    await svc.create_link(
        tree_id, kind="partner", person_id=poly.id, other_person_id=p1.id
    )
    await asyncio.sleep(0.01)
    p2 = await _standalone(svc, tree_id, "P2")
    second_union = await svc.create_link(
        tree_id, kind="partner", person_id=poly.id, other_person_id=p2.id
    )
    assert second_union.union is not None
    new_child = await _standalone(svc, tree_id, "NuevoHijo")
    chosen = await svc.create_link(
        tree_id,
        kind="parent_child",
        person_id=poly.id,
        other_person_id=new_child.id,
    )
    assert chosen.union is not None
    assert chosen.union.id == second_union.union.id

    undo = await svc.undo(tree_id, chosen.undo_token)
    assert undo.action == "create_link"
    # The prior union state (without the child) is restored exactly.
    after_undo = await svc.get_subgraph(tree_id)
    restored_union = next(
        union for union in after_undo.unions if union.id == second_union.union.id
    )
    assert restored_union.children == []


async def test_create_link_rejects_ancestry_cycle(db: DatabaseResources) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    a = await _standalone(svc, tree_id, "A")
    b = await _standalone(svc, tree_id, "B")
    c = await _standalone(svc, tree_id, "C")
    await svc.create_link(
        tree_id, kind="parent_child", person_id=a.id, other_person_id=b.id
    )
    await svc.create_link(
        tree_id, kind="parent_child", person_id=b.id, other_person_id=c.id
    )
    before = await svc.get_subgraph(tree_id)
    with pytest.raises(AncestryCycleError) as excinfo:
        await svc.create_link(
            tree_id, kind="parent_child", person_id=c.id, other_person_id=a.id
        )
    assert excinfo.value.code == "ancestry_cycle"
    after = await svc.get_subgraph(tree_id)
    assert {link.id for link in after.links} == {link.id for link in before.links}


async def test_delete_link_partner_no_children_and_undo(
    db: DatabaseResources,
) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    a = await _standalone(svc, tree_id, "A")
    b = await _standalone(svc, tree_id, "B")
    created = await svc.create_link(
        tree_id, kind="partner", person_id=a.id, other_person_id=b.id
    )
    assert created.union is not None
    before = await svc.get_subgraph(tree_id)
    before_union = next(u for u in before.unions if u.id == created.union.id)

    deleted = await svc.delete_link(tree_id, created.link.id)
    assert deleted.deleted_link_id == created.link.id
    after = await svc.get_subgraph(tree_id)
    assert after.unions == []
    assert after.links == []
    assert {p.id for p in after.persons} == {a.id, b.id}

    undo = await svc.undo(tree_id, deleted.undo_token)
    assert undo.action == "delete_link"
    restored = await svc.get_subgraph(tree_id)
    assert len(restored.unions) == 1
    assert restored.unions[0] == before_union
    assert {link.id for link in restored.links} == {created.link.id}
    with pytest.raises(ConflictError):
        await svc.undo(tree_id, deleted.undo_token)


async def test_delete_link_partner_with_children_splits_and_undo(
    db: DatabaseResources,
) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    a = await _standalone(svc, tree_id, "A")
    b = await _standalone(svc, tree_id, "B")
    c1 = await _standalone(svc, tree_id, "C1")
    c2 = await _standalone(svc, tree_id, "C2")
    partner_link = await svc.create_link(
        tree_id, kind="partner", person_id=a.id, other_person_id=b.id
    )
    assert partner_link.union is not None
    await svc.create_link(
        tree_id, kind="parent_child", person_id=a.id, other_person_id=c1.id
    )
    await svc.create_link(
        tree_id, kind="parent_child", person_id=a.id, other_person_id=c2.id
    )
    before = await svc.get_subgraph(tree_id)
    before_union = next(u for u in before.unions if u.id == partner_link.union.id)
    before_links = {link.id for link in before.links}
    assert len(before_links) == 5  # partner + 2 parents x 2 children

    deleted = await svc.delete_link(tree_id, partner_link.link.id)
    after = await svc.get_subgraph(tree_id)
    assert len(after.unions) == 2
    assert all(len(union.partners) == 1 for union in after.unions)
    assert all(set(union.children) == {c1.id, c2.id} for union in after.unions)
    assert {union.partners[0] for union in after.unions} == {a.id, b.id}
    assert not any(link.kind == "partner" for link in after.links)
    child_links = [link for link in after.links if link.kind == "parent_child"]
    assert len(child_links) == 4
    assert all(link.source_person_id in {a.id, b.id} for link in child_links)
    assert all(link.target_person_id in {c1.id, c2.id} for link in child_links)
    assert {p.id for p in after.persons} == {a.id, b.id, c1.id, c2.id}

    await svc.undo(tree_id, deleted.undo_token)
    restored = await svc.get_subgraph(tree_id)
    assert len(restored.unions) == 1
    assert restored.unions[0] == before_union
    assert {link.id for link in restored.links} == before_links


async def test_delete_link_parent_child_single_parent_and_undo(
    db: DatabaseResources,
) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    parent = await _standalone(svc, tree_id, "P")
    child = await _standalone(svc, tree_id, "C")
    link = await svc.create_link(
        tree_id,
        kind="parent_child",
        person_id=parent.id,
        other_person_id=child.id,
    )
    assert link.union is not None
    before = await svc.get_subgraph(tree_id)
    before_union = next(u for u in before.unions if u.id == link.union.id)

    deleted = await svc.delete_link(tree_id, link.link.id)
    after = await svc.get_subgraph(tree_id)
    assert after.unions == []
    assert after.links == []
    assert {p.id for p in after.persons} == {parent.id, child.id}
    await svc.undo(tree_id, deleted.undo_token)
    restored = await svc.get_subgraph(tree_id)
    assert restored.unions == [before_union]
    assert [link.id for link in restored.links] == [link.link.id]

    # Single parent with two children: only the selected link is removed.
    second_child = await _standalone(svc, tree_id, "C2")
    second_link = await svc.create_link(
        tree_id,
        kind="parent_child",
        person_id=parent.id,
        other_person_id=second_child.id,
    )
    assert second_link.union is not None
    before_two = await svc.get_subgraph(tree_id)
    before_two_union = next(
        u for u in before_two.unions if u.id == link.union.id
    )
    deleted_two = await svc.delete_link(tree_id, link.link.id)
    after_two = await svc.get_subgraph(tree_id)
    assert len(after_two.unions) == 1
    assert after_two.unions[0].partners == [parent.id]
    assert after_two.unions[0].children == [second_child.id]
    assert [link.id for link in after_two.links] == [second_link.link.id]
    assert {p.id for p in after_two.persons} == {
        parent.id,
        child.id,
        second_child.id,
    }
    undo_two = await svc.undo(tree_id, deleted_two.undo_token)
    assert undo_two.undone is True
    restored_two = await svc.get_subgraph(tree_id)
    assert restored_two.unions[0] == before_two_union
    assert {link.id for link in restored_two.links} == {
        link.link.id,
        second_link.link.id,
    }


async def test_delete_link_parent_child_two_partners_splits_and_undo(
    db: DatabaseResources,
) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    a = await _standalone(svc, tree_id, "A")
    b = await _standalone(svc, tree_id, "B")
    c = await _standalone(svc, tree_id, "C")
    d = await _standalone(svc, tree_id, "D")
    partner = await svc.create_link(
        tree_id, kind="partner", person_id=a.id, other_person_id=b.id
    )
    assert partner.union is not None
    link_c = await svc.create_link(
        tree_id, kind="parent_child", person_id=a.id, other_person_id=c.id
    )
    await svc.create_link(
        tree_id, kind="parent_child", person_id=a.id, other_person_id=d.id
    )
    before = await svc.get_subgraph(tree_id)
    before_union = next(u for u in before.unions if u.id == partner.union.id)
    before_links = {link.id for link in before.links}
    assert len(before_links) == 5

    deleted = await svc.delete_link(tree_id, link_c.link.id)
    after = await svc.get_subgraph(tree_id)
    assert len(after.unions) == 2
    kept_union = next(u for u in after.unions if u.id == before_union.id)
    split_union = next(u for u in after.unions if u.id != before_union.id)
    assert set(kept_union.partners) == {a.id, b.id}
    assert kept_union.children == [d.id]
    assert split_union.partners == [b.id]
    assert split_union.children == [c.id]
    after_link_ids = {link.id for link in after.links}
    assert link_c.link.id not in after_link_ids
    assert make_partner_link_id(kept_union.id, a.id, b.id) in after_link_ids
    assert make_parent_child_link_id(kept_union.id, a.id, d.id) in after_link_ids
    assert make_parent_child_link_id(kept_union.id, b.id, d.id) in after_link_ids
    assert make_parent_child_link_id(split_union.id, b.id, c.id) in after_link_ids

    await svc.undo(tree_id, deleted.undo_token)
    restored = await svc.get_subgraph(tree_id)
    assert len(restored.unions) == 1
    assert restored.unions[0] == before_union
    assert {link.id for link in restored.links} == before_links


async def test_delete_link_parent_child_with_two_partners_only_child(
    db: DatabaseResources,
) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    a = await _standalone(svc, tree_id, "A")
    b = await _standalone(svc, tree_id, "B")
    c = await _standalone(svc, tree_id, "C")
    partner = await svc.create_link(
        tree_id, kind="partner", person_id=a.id, other_person_id=b.id
    )
    assert partner.union is not None
    link = await svc.create_link(
        tree_id, kind="parent_child", person_id=a.id, other_person_id=c.id
    )
    deleted = await svc.delete_link(tree_id, link.link.id)
    after = await svc.get_subgraph(tree_id)
    assert len(after.unions) == 2
    assert any(
        union.id == partner.union.id
        and set(union.partners) == {a.id, b.id}
        and union.children == []
        for union in after.unions
    )
    assert sum(1 for link_view in after.links if link_view.kind == "partner") == 1
    assert sum(
        1 for link_view in after.links if link_view.kind == "parent_child"
    ) == 1
    await svc.undo(tree_id, deleted.undo_token)
    restored = await svc.get_subgraph(tree_id)
    assert len(restored.unions) == 1


async def test_delete_link_not_found_cases(db: DatabaseResources) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    other_tree = await svc.create_tree(create_root_person=False)
    a = await _standalone(svc, tree_id, "A")
    b = await _standalone(svc, tree_id, "B")
    created = await svc.create_link(
        tree_id, kind="partner", person_id=a.id, other_person_id=b.id
    )
    assert created.union is not None

    with pytest.raises(NotFoundError):
        await svc.delete_link(tree_id, "not-a-link")
    with pytest.raises(NotFoundError):
        await svc.delete_link(tree_id, f"partner:{uuid4()}:{a.id}:{b.id}")
    with pytest.raises(NotFoundError):
        await svc.delete_link(
            other_tree.tree.id, created.link.id
        )
    with pytest.raises(NotFoundError):
        await svc.delete_link(tree_id, f"partner:{created.union.id}:{a.id}:{uuid4()}")
    with pytest.raises(NotFoundError):
        await svc.delete_link(
            tree_id, f"parent_child:{created.union.id}:{a.id}:{b.id}"
        )
    with pytest.raises(NotFoundError):
        await svc.delete_link(uuid4(), created.link.id)
