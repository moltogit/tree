"""Shared helpers for GEDCOM unit tests."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from tree_app.application.dto import SubgraphView
from tree_app.domain.entities.person import Person
from tree_app.domain.entities.tree import Tree
from tree_app.domain.entities.union import Union
from tree_app.domain.errors import ValidationError
from tree_app.infrastructure.gedcom.models import GedcomDocument

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def view_from_document(
    document: GedcomDocument, *, tree_name: str = "Familia"
) -> SubgraphView:
    tree = Tree(id=uuid4(), name=tree_name, created_at=NOW, updated_at=NOW)
    persons: list[Person] = []
    by_xref: dict[str, Person] = {}
    for gp in document.persons:
        person = Person.create(
            tree.id,
            gp.display_name,
            gender=gp.gender,
            birth_date=gp.birth_date,
            death_date=gp.death_date,
            birth_place=gp.birth_place,
            death_place=gp.death_place,
            notes=gp.notes,
            now=NOW,
        )
        persons.append(person)
        by_xref[gp.xref] = person
    unions: list[Union] = []
    for gf in document.families:
        partners = [by_xref[x].id for x in gf.partner_xrefs if x in by_xref]
        children = [by_xref[x].id for x in gf.child_xrefs if x in by_xref]
        if not partners and not children:
            continue
        try:
            unions.append(
                Union.create(tree.id, partners=partners, children=children, now=NOW)
            )
        except ValidationError:
            continue
    return SubgraphView(tree=tree, persons=persons, unions=unions, links=[])


def normalized_graph(
    document: GedcomDocument,
) -> tuple[
    list[tuple[str, str, str | None, str | None, str | None, str | None, str | None]],
    list[tuple[tuple[str, ...], tuple[str, ...]]],
]:
    profile_type = tuple[
        str, str, str | None, str | None, str | None, str | None, str | None
    ]
    profiles: dict[str, profile_type] = {}
    for person in document.persons:
        profile = (
            person.display_name,
            person.gender.value,
            person.birth_date.raw if person.birth_date is not None else None,
            person.death_date.raw if person.death_date is not None else None,
            person.birth_place,
            person.death_place,
            person.notes,
        )
        profiles[person.xref] = profile
    persons_sorted = sorted(profiles.values())
    families_sorted = sorted(
        (
            tuple(sorted(profiles[xref] for xref in family.partner_xrefs)),
            tuple(profiles[xref] for xref in family.child_xrefs),
        )
        for family in document.families
    )
    return persons_sorted, families_sorted
