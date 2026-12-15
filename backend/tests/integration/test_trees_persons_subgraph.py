from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from sqlalchemy import select

from tree_app.domain import (
    ChronologicalInconsistencyError,
    FuzzyDate,
    Gender,
    NotFoundError,
    Point,
    TreeMismatchError,
    ValidationError,
)
from tree_app.infrastructure.db.models import PersonModel

if TYPE_CHECKING:
    from tree_app.application.services.graph_service import TreeService
    from tree_app.infrastructure.db.wiring import DatabaseResources


def service(db: DatabaseResources) -> TreeService:
    return db.tree_service


async def test_tree_crud_and_root_person(db: DatabaseResources) -> None:
    svc = service(db)
    created = await svc.create_tree()
    assert created.tree.name == "Mi árbol"
    assert created.root_person is not None
    assert created.root_person.display_name == "Sin nombre"
    assert created.root_person.tree_id == created.tree.id

    listed = await svc.list_trees()
    assert [tree.id for tree in listed] == [created.tree.id]

    fetched = await svc.get_tree(created.tree.id)
    assert fetched == created.tree

    renamed = await svc.update_tree(created.tree.id, "  Familia Pérez  ")
    assert renamed.name == "Familia Pérez"
    assert renamed.updated_at >= created.tree.updated_at

    with pytest.raises(ValidationError):
        await svc.update_tree(created.tree.id, "   ")
    with pytest.raises(NotFoundError):
        await svc.update_tree(uuid4(), "x")

    empty = await svc.create_tree(name="Vacío", create_root_person=False)
    assert empty.root_person is None
    subgraph = await svc.get_subgraph(empty.tree.id)
    assert subgraph.persons == []
    assert subgraph.unions == []
    assert subgraph.links == []


async def test_missing_tree_and_person(db: DatabaseResources) -> None:
    svc = service(db)
    unknown = uuid4()
    with pytest.raises(NotFoundError):
        await svc.get_tree(unknown)
    with pytest.raises(NotFoundError):
        await svc.update_tree(unknown, "x")
    with pytest.raises(NotFoundError):
        await svc.get_person(unknown)


async def test_update_person_partial_validation_and_undo(db: DatabaseResources) -> None:
    svc = service(db)
    created = await svc.create_tree()
    person = created.root_person
    assert person is not None

    result = await svc.update_person(
        person.id,
        {
            "display_name": "  Ana Pérez  ",
            "gender": "female",
            "birth_date": FuzzyDate.parse("1900-05"),
            "death_date": FuzzyDate.parse("1980"),
            "birth_place": "  Buenos Aires  ",
            "death_place": "Córdoba",
            "notes": "  nota  ",
            "position": Point(10.5, -2.25),
        },
    )
    updated = result.person
    assert updated.display_name == "Ana Pérez"
    assert updated.gender is Gender.FEMALE
    assert updated.birth_date == FuzzyDate.parse("1900-05")
    assert updated.death_date == FuzzyDate.parse("1980")
    assert updated.birth_place == "Buenos Aires"
    assert updated.death_place == "Córdoba"
    assert updated.notes == "nota"
    assert updated.position == Point(10.5, -2.25)
    assert updated.updated_at >= person.updated_at
    assert result.undo_token is not None

    partial = await svc.update_person(
        person.id, {"gender": Gender.MALE, "death_date": None}
    )
    assert partial.person.gender is Gender.MALE
    assert partial.person.death_date is None
    assert partial.person.display_name == "Ana Pérez"

    cleared = await svc.update_person(
        person.id,
        {
            "birth_place": None,
            "death_place": None,
            "notes": None,
            "position": None,
        },
    )
    assert cleared.person.birth_place is None
    assert cleared.person.death_place is None
    assert cleared.person.notes is None
    assert cleared.person.position is None

    noop = await svc.update_person(person.id, {})
    assert noop.person.display_name == "Ana Pérez"
    assert noop.undo_token is not None

    undo = await svc.undo(created.tree.id, result.undo_token or "")
    assert undo.undone is True
    assert undo.action == "update_person"
    restored = await svc.get_person(person.id)
    assert restored.display_name == "Sin nombre"
    assert restored.gender is Gender.UNKNOWN
    assert restored.birth_date is None
    assert restored.birth_place is None

    with pytest.raises(ValidationError):
        await svc.update_person(person.id, {"unknown_field": 1})
    with pytest.raises(ValidationError):
        await svc.update_person(person.id, {"display_name": 123})
    with pytest.raises(ValidationError):
        await svc.update_person(person.id, {"display_name": "   "})
    with pytest.raises(ValidationError):
        await svc.update_person(person.id, {"gender": "not-a-gender"})
    with pytest.raises(ValidationError):
        await svc.update_person(person.id, {"gender": 3})
    with pytest.raises(ValidationError):
        await svc.update_person(person.id, {"birth_date": "1900"})
    with pytest.raises(ValidationError):
        await svc.update_person(person.id, {"death_date": "1980"})
    with pytest.raises(ValidationError):
        await svc.update_person(person.id, {"birth_place": 5})
    with pytest.raises(ValidationError):
        await svc.update_person(person.id, {"death_place": 5})
    with pytest.raises(ValidationError):
        await svc.update_person(person.id, {"notes": 5})
    with pytest.raises(ValidationError):
        await svc.update_person(person.id, {"position": {"x": 1, "y": 2}})
    with pytest.raises(NotFoundError):
        await svc.update_person(uuid4(), {"notes": "x"})

    # Death before birth is rejected and leaves the stored row unchanged.
    with pytest.raises(ChronologicalInconsistencyError):
        await svc.update_person(
            person.id,
            {
                "birth_date": FuzzyDate.parse("1990"),
                "death_date": FuzzyDate.parse("1980"),
            },
        )
    assert (await svc.get_person(person.id)).birth_date is None


async def test_subgraph_links_and_recursive_neighborhood(
    db: DatabaseResources,
) -> None:
    svc = service(db)
    created = await svc.create_tree()
    root = created.root_person
    assert root is not None
    tree_id = created.tree.id

    parent = await svc.quick_create_person(tree_id, display_name="P0")
    p1 = await svc.quick_create_person(
        tree_id,
        display_name="P1",
        relative_to_person_id=parent.person.id,
        relation_kind="child",
    )
    p1_partner = await svc.quick_create_person(
        tree_id,
        display_name="P1S",
        relative_to_person_id=p1.person.id,
        relation_kind="partner",
    )
    p2 = await svc.quick_create_person(
        tree_id,
        display_name="P2",
        relative_to_person_id=p1.person.id,
        relation_kind="child",
    )
    p3 = await svc.quick_create_person(
        tree_id,
        display_name="P3",
        relative_to_person_id=p2.person.id,
        relation_kind="child",
    )

    full = await svc.get_subgraph(tree_id)
    assert len(full.persons) == 6  # root + P0 + P1 + P1S + P2 + P3
    assert len(full.links) > 0
    assert len({link.id for link in full.links}) == len(full.links)
    assert all(
        link.id.startswith(("partner:", "parent_child:")) for link in full.links
    )
    assert all(link.tree_id == tree_id for link in full.links)
    assert {link.kind for link in full.links} == {"partner", "parent_child"}

    depth1 = await svc.get_subgraph(tree_id, root_person_id=parent.person.id, depth=1)
    assert {p.id for p in depth1.persons} == {parent.person.id, p1.person.id}
    assert all(
        set(union.partners) <= {p.id for p in depth1.persons}
        and set(union.children) <= {p.id for p in depth1.persons}
        for union in depth1.unions
    )

    depth2 = await svc.get_subgraph(tree_id, root_person_id=parent.person.id, depth=2)
    assert {p.id for p in depth2.persons} == {
        parent.person.id,
        p1.person.id,
        p1_partner.person.id,
        p2.person.id,
    }

    depth3 = await svc.get_subgraph(tree_id, root_person_id=parent.person.id, depth=3)
    assert p3.person.id in {p.id for p in depth3.persons}

    # Unknown root, cross-tree root and invalid depth are rejected.
    with pytest.raises(NotFoundError):
        await svc.get_subgraph(tree_id, root_person_id=uuid4())
    other_tree = await svc.create_tree(name="Otro")
    assert other_tree.root_person is not None
    with pytest.raises(TreeMismatchError):
        await svc.get_subgraph(tree_id, root_person_id=other_tree.root_person.id)
    with pytest.raises(ValidationError):
        await svc.get_subgraph(tree_id, depth=0)
    with pytest.raises(ValidationError):
        await svc.get_subgraph(tree_id, depth=13)

    deleted = await svc.delete_person(p1_partner.person.id)
    assert deleted.deleted_person_id == p1_partner.person.id
    after_delete = await svc.get_subgraph(tree_id)
    assert p1_partner.person.id not in {p.id for p in after_delete.persons}
    with pytest.raises(NotFoundError):
        await svc.get_person(p1_partner.person.id)
    # Row remains in DB, only soft-deleted.
    async with db.session_factory() as session:
        row = await session.scalar(
            select(PersonModel).where(PersonModel.id == p1_partner.person.id)
        )
        assert row is not None
        assert row.is_deleted is True
        assert row.deleted_at is not None
