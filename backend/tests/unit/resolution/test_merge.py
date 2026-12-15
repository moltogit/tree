"""Unit tests for the pure merge planner."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from tree_app.domain.entities.person import Person
from tree_app.domain.entities.union import Union
from tree_app.domain.errors import (
    ChronologicalInconsistencyError,
    ConflictError,
)
from tree_app.domain.resolution.merge import plan_person_merge
from tree_app.domain.value_objects.fuzzy_date import FuzzyDate
from tree_app.domain.value_objects.person_values import Gender, Point

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def person(
    tree_id: UUID,
    name: str,
    *,
    person_id: UUID | None = None,
    gender: Gender = Gender.UNKNOWN,
    birth: str | None = None,
    death: str | None = None,
    birth_place: str | None = None,
    death_place: str | None = None,
    notes: str | None = None,
    position: Point | None = None,
) -> Person:
    return Person(
        id=person_id if person_id is not None else uuid4(),
        tree_id=tree_id,
        display_name=name,
        gender=gender,
        birth_date=FuzzyDate.parse(birth) if birth is not None else None,
        death_date=FuzzyDate.parse(death) if death is not None else None,
        birth_place=birth_place,
        death_place=death_place,
        notes=notes,
        position=position,
        created_at=NOW,
        updated_at=NOW,
    )


def union(
    tree_id: UUID,
    partners: list[UUID],
    children: list[UUID],
    *,
    offset: int = 0,
) -> Union:
    return Union.create(
        tree_id,
        partners=partners,
        children=children,
        now=NOW + timedelta(seconds=offset),
    )


def test_plan_merges_fields_notes_and_relinks_unions() -> None:
    tree_id = uuid4()
    primary = person(
        tree_id,
        "José Pérez",
        gender=Gender.MALE,
        birth="1950-05-10",
        notes="Relojero",
        position=Point(1.0, 2.0),
    )
    secondary = person(
        tree_id,
        "Jose Perez",
        birth="1950-05-10",
        death="2000",
        birth_place="Rosario",
        death_place="Santa Fe",
        notes="Vivió en Rosario",
    )
    partner = person(tree_id, "Marta")
    other_partner = person(tree_id, "Carlos")
    child = person(tree_id, "Lucía")
    second_child = person(tree_id, "Pedro")

    shared = union(tree_id, [primary.id, partner.id], [child.id])
    duplicate = union(
        tree_id, [secondary.id, partner.id], [child.id, second_child.id], offset=1
    )
    second_family = union(tree_id, [secondary.id, other_partner.id], [], offset=2)
    as_child = union(tree_id, [partner.id], [secondary.id], offset=3)
    self_conflict = union(tree_id, [secondary.id], [primary.id], offset=4)

    plan = plan_person_merge(
        primary,
        secondary,
        [shared, duplicate, second_family, as_child, self_conflict],
        now=NOW + timedelta(hours=1),
    )

    merged = plan.primary
    assert merged.id == primary.id
    assert merged.display_name == "José Pérez"
    assert merged.gender is Gender.MALE
    assert merged.birth_date == primary.birth_date
    assert merged.death_date == FuzzyDate.parse("2000")
    assert merged.birth_place == "Rosario"
    assert merged.death_place == "Santa Fe"
    assert merged.notes == "Relojero\n\nVivió en Rosario"
    assert merged.position == Point(1.0, 2.0)
    assert merged.created_at == NOW
    assert merged.updated_at == NOW + timedelta(hours=1)

    assert plan.moved_links == 4
    assert all(secondary.id not in item.partners for item in plan.unions)
    assert all(secondary.id not in item.children for item in plan.unions)
    assert all(
        len(item.partners) == len(set(item.partners)) for item in plan.unions
    )
    assert all(
        len(item.children) == len(set(item.children)) for item in plan.unions
    )
    assert all(not (set(item.partners) & set(item.children)) for item in plan.unions)

    couple_unions = [
        item
        for item in plan.unions
        if {primary.id, partner.id} == set(item.partners)
    ]
    assert len(couple_unions) == 1
    assert set(couple_unions[0].children) == {child.id, second_child.id}
    assert any(
        {primary.id, other_partner.id} == set(item.partners)
        for item in plan.unions
    )
    assert any(
        partner.id in item.partners and primary.id in item.children
        for item in plan.unions
    )
    assert all(item.partners or item.children for item in plan.unions)


def test_plan_keeps_primary_values_and_uses_secondary_gender_when_unknown() -> None:
    tree_id = uuid4()
    primary = person(tree_id, "Ana", notes="igual")
    secondary = person(tree_id, "Ana", gender=Gender.FEMALE, notes="igual")
    plan = plan_person_merge(primary, secondary, [])
    assert plan.primary.gender is Gender.FEMALE
    assert plan.primary.notes == "igual"
    assert plan.primary.birth_place is None
    assert plan.unions == []
    assert plan.moved_links == 0


def test_plan_handles_duplicate_membership_inside_one_union() -> None:
    tree_id = uuid4()
    primary = person(tree_id, "Ana")
    secondary = person(tree_id, "Ana")
    child = person(tree_id, "Hija")
    duplicated = union(tree_id, [primary.id, secondary.id], [child.id])
    plan = plan_person_merge(primary, secondary, [duplicated])
    assert plan.moved_links == 1
    assert len(plan.unions) == 1
    assert plan.unions[0].partners == [primary.id]
    assert plan.unions[0].children == [child.id]


def test_plan_rejects_cycles_tree_mismatch_and_same_person() -> None:
    tree_id = uuid4()
    other_tree = uuid4()
    primary = person(tree_id, "P")
    secondary = person(tree_id, "S")
    middle = person(tree_id, "M")
    with pytest.raises(ConflictError) as same:
        plan_person_merge(primary, primary, [])
    assert same.value.code == "same_person"
    with pytest.raises(ConflictError) as mismatch:
        plan_person_merge(primary, person(other_tree, "S"), [])
    assert mismatch.value.code == "tree_mismatch"

    down = union(tree_id, [secondary.id], [middle.id])
    up = union(tree_id, [middle.id], [primary.id])
    with pytest.raises(ConflictError) as cycle:
        plan_person_merge(primary, secondary, [down, up])
    assert cycle.value.code == "merge_cycle"


def test_plan_validates_merged_chronology() -> None:
    tree_id = uuid4()
    primary = person(tree_id, "Ana", birth="1990")
    secondary = person(tree_id, "Ana", death="1980")
    with pytest.raises(ChronologicalInconsistencyError):
        plan_person_merge(primary, secondary, [])
