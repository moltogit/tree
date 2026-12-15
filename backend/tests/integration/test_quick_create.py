from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import select

from tree_app.application.link_ids import (
    make_parent_child_link_id,
    make_partner_link_id,
)
from tree_app.domain import NotFoundError, Point, TreeMismatchError, ValidationError
from tree_app.infrastructure.db.models import UnionModel

if TYPE_CHECKING:
    from tree_app.application.services.graph_service import TreeService
    from tree_app.infrastructure.db.wiring import DatabaseResources


def service(db: DatabaseResources) -> TreeService:
    return db.tree_service


async def test_quick_create_standalone_and_validation(db: DatabaseResources) -> None:
    svc = service(db)
    tree = await svc.create_tree(create_root_person=False)
    tree_id = tree.tree.id

    standalone = await svc.quick_create_person(
        tree_id, display_name="  Sol  ", position=Point(1.0, 2.5)
    )
    assert standalone.person.display_name == "Sol"
    assert standalone.person.position == Point(1.0, 2.5)
    assert standalone.links == []
    assert standalone.union is None
    assert standalone.undo_token

    defaulted = await svc.quick_create_person(tree_id, display_name="   ")
    assert defaulted.person.display_name == "Sin nombre"
    no_relative_kind = await svc.quick_create_person(
        tree_id, relation_kind="child"
    )
    assert no_relative_kind.union is None
    assert no_relative_kind.links == []

    with pytest.raises(ValidationError):
        await svc.quick_create_person(
            tree_id, relative_to_person_id=standalone.person.id
        )
    with pytest.raises(ValidationError):
        await svc.quick_create_person(
            tree_id,
            relative_to_person_id=standalone.person.id,
            relation_kind="sibling",
        )
    with pytest.raises(ValidationError):
        await svc.quick_create_person(tree_id, relation_kind="bogus")
    from uuid import uuid4

    with pytest.raises(NotFoundError):
        await svc.quick_create_person(
            tree_id,
            relative_to_person_id=uuid4(),
            relation_kind="child",
        )
    with pytest.raises(NotFoundError):
        await svc.quick_create_person(uuid4(), display_name="X")

    other_tree = await svc.create_tree(create_root_person=False)
    # Relative from another tree triggers TreeMismatch.
    other_person = (
        await svc.quick_create_person(other_tree.tree.id, display_name="Ajeno")
    ).person
    with pytest.raises(TreeMismatchError):
        await svc.quick_create_person(
            tree_id, relative_to_person_id=other_person.id, relation_kind="partner"
        )


async def test_quick_create_parent_semantics_and_links(db: DatabaseResources) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id
    relative = (await svc.quick_create_person(tree_id, display_name="Hijo")).person

    first_parent = await svc.quick_create_person(
        tree_id,
        display_name="Padre1",
        relative_to_person_id=relative.id,
        relation_kind="parent",
    )
    assert first_parent.union is not None
    union_id = first_parent.union.id
    assert first_parent.union.partners == [first_parent.person.id]
    assert first_parent.union.children == [relative.id]
    assert [link.id for link in first_parent.links] == [
        make_parent_child_link_id(
            union_id, first_parent.person.id, relative.id
        )
    ]

    second_parent = await svc.quick_create_person(
        tree_id,
        display_name="Padre2",
        relative_to_person_id=relative.id,
        relation_kind="parent",
    )
    assert second_parent.union is not None
    assert second_parent.union.id == union_id
    assert set(second_parent.union.partners) == {
        first_parent.person.id,
        second_parent.person.id,
    }
    expected = {
        make_partner_link_id(
            union_id, first_parent.person.id, second_parent.person.id
        ),
        make_parent_child_link_id(union_id, second_parent.person.id, relative.id),
    }
    assert {link.id for link in second_parent.links} == expected
    assert {link.kind for link in second_parent.links} == {
        "partner",
        "parent_child",
    }

    # A third parent cannot be added to a full union: a new union is created.
    third_parent = await svc.quick_create_person(
        tree_id,
        display_name="Padre3",
        relative_to_person_id=relative.id,
        relation_kind="parent",
    )
    assert third_parent.union is not None
    assert third_parent.union.id != union_id
    assert third_parent.union.partners == [third_parent.person.id]
    assert third_parent.union.children == [relative.id]

    # Adding a parent to a single-parent union propagates to all its children.
    other_child = (
        await svc.quick_create_person(
            tree_id,
            display_name="Hermano",
            relative_to_person_id=first_parent.person.id,
            relation_kind="child",
        )
    ).person
    # relative is now child of union [Padre1, Padre2]; create a family where the
    # single-parent union has two children.
    solo = (await svc.quick_create_person(tree_id, display_name="Solo")).person
    child1 = (
        await svc.quick_create_person(
            tree_id,
            display_name="C1",
            relative_to_person_id=solo.id,
            relation_kind="child",
        )
    ).person
    child2 = (
        await svc.quick_create_person(
            tree_id,
            display_name="C2",
            relative_to_person_id=solo.id,
            relation_kind="child",
        )
    ).person
    added_parent = await svc.quick_create_person(
        tree_id,
        display_name="NuevaPareja",
        relative_to_person_id=child1.id,
        relation_kind="parent",
    )
    assert added_parent.union is not None
    assert set(added_parent.union.children) == {child1.id, child2.id}
    expected_added = {
        make_partner_link_id(
            added_parent.union.id, solo.id, added_parent.person.id
        ),
        make_parent_child_link_id(
            added_parent.union.id, added_parent.person.id, child1.id
        ),
        make_parent_child_link_id(
            added_parent.union.id, added_parent.person.id, child2.id
        ),
    }
    assert {link.id for link in added_parent.links} == expected_added
    full = await svc.get_subgraph(tree_id)
    assert expected_added <= {link.id for link in full.links}
    assert other_child.id in {person.id for person in full.persons}


async def test_quick_create_partner_semantics_and_multiple_marriages(
    db: DatabaseResources,
) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id

    solo = (await svc.quick_create_person(tree_id, display_name="Solo")).person
    first_child = (
        await svc.quick_create_person(
            tree_id,
            display_name="Hijo1",
            relative_to_person_id=solo.id,
            relation_kind="child",
        )
    ).person
    solo_union = (await svc.get_subgraph(tree_id)).unions[0]
    assert solo_union.partners == [solo.id]

    partner = await svc.quick_create_person(
        tree_id,
        display_name="Pareja",
        relative_to_person_id=solo.id,
        relation_kind="partner",
    )
    assert partner.union is not None
    assert partner.union.id == solo_union.id
    assert set(partner.union.partners) == {solo.id, partner.person.id}
    expected = {
        make_partner_link_id(solo_union.id, solo.id, partner.person.id),
        make_parent_child_link_id(
            solo_union.id, partner.person.id, first_child.id
        ),
    }
    assert {link.id for link in partner.links} == expected
    full = await svc.get_subgraph(tree_id)
    all_link_ids = {link.id for link in full.links}
    assert expected <= all_link_ids
    assert (
        make_parent_child_link_id(solo_union.id, solo.id, first_child.id)
        in all_link_ids
    )

    # solo already has a full union: new partner creates another union.
    second_partner = await svc.quick_create_person(
        tree_id,
        display_name="Pareja2",
        relative_to_person_id=solo.id,
        relation_kind="partner",
    )
    assert second_partner.union is not None
    assert second_partner.union.id != solo_union.id
    assert set(second_partner.union.partners) == {
        solo.id,
        second_partner.person.id,
    }
    assert [link.id for link in second_partner.links] == [
        make_partner_link_id(
            second_partner.union.id, solo.id, second_partner.person.id
        )
    ]

    # A person who is only a child in a union has no partner union yet.
    child_only = (
        await svc.quick_create_person(
            tree_id,
            display_name="Nieta",
            relative_to_person_id=first_child.id,
            relation_kind="child",
        )
    ).person
    child_partner = await svc.quick_create_person(
        tree_id,
        display_name="ParejaNieta",
        relative_to_person_id=child_only.id,
        relation_kind="partner",
    )
    assert child_partner.union is not None
    assert set(child_partner.union.partners) == {
        child_only.id,
        child_partner.person.id,
    }


async def test_quick_create_child_semantics_and_most_recent_union(
    db: DatabaseResources,
) -> None:
    svc = service(db)
    tree_id = (await svc.create_tree(create_root_person=False)).tree.id

    person = (await svc.quick_create_person(tree_id, display_name="P")).person
    first_child = await svc.quick_create_person(
        tree_id,
        display_name="C1",
        relative_to_person_id=person.id,
        relation_kind="child",
    )
    assert first_child.union is not None
    assert first_child.union.partners == [person.id]
    assert [link.id for link in first_child.links] == [
        make_parent_child_link_id(
            first_child.union.id, person.id, first_child.person.id
        )
    ]

    partner = await svc.quick_create_person(
        tree_id,
        display_name="Pareja",
        relative_to_person_id=person.id,
        relation_kind="partner",
    )
    assert partner.union is not None
    second_child = await svc.quick_create_person(
        tree_id,
        display_name="C2",
        relative_to_person_id=person.id,
        relation_kind="child",
    )
    assert second_child.union is not None
    assert second_child.union.id == first_child.union.id
    expected = {
        make_parent_child_link_id(
            second_child.union.id, person.id, second_child.person.id
        ),
        make_parent_child_link_id(
            second_child.union.id, partner.person.id, second_child.person.id
        ),
    }
    assert {link.id for link in second_child.links} == expected

    # Create a second (newer) union for person, then the next child must land
    # in the most recently updated union.
    await asyncio.sleep(0.01)
    newer_partner = await svc.quick_create_person(
        tree_id,
        display_name="Pareja2",
        relative_to_person_id=person.id,
        relation_kind="partner",
    )
    assert newer_partner.union is not None
    assert newer_partner.union.id != first_child.union.id
    # Touch the older union to make it clearly older than the new one.
    async with db.session_factory() as session:
        row = await session.scalar(
            select(UnionModel).where(UnionModel.id == first_child.union.id)
        )
        assert row is not None
        row.updated_at = row.updated_at.replace(year=row.updated_at.year - 1)
        await session.commit()
    third_child = await svc.quick_create_person(
        tree_id,
        display_name="C3",
        relative_to_person_id=person.id,
        relation_kind="child",
    )
    assert third_child.union is not None
    assert third_child.union.id == newer_partner.union.id
    assert set(third_child.union.partners) == {
        person.id,
        newer_partner.person.id,
    }
