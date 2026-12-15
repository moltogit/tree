"""Unit tests for the GEDCOM exporter and parse/export round-trips."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from tests.unit.gedcom.helpers import (
    NOW,
    normalized_graph,
    view_from_document,
)

from tree_app.application.dto import SubgraphView
from tree_app.domain.entities.person import Person
from tree_app.domain.entities.tree import Tree
from tree_app.domain.entities.union import Union
from tree_app.domain.errors import ValidationError
from tree_app.domain.value_objects.fuzzy_date import FuzzyDate
from tree_app.domain.value_objects.person_values import Gender
from tree_app.infrastructure.gedcom.exporter import export_subgraph
from tree_app.infrastructure.gedcom.parser import parse_gedcom

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "gedcom"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("fixture", ["familia_55.ged", "familia_70.ged", "especiales.ged"])
@pytest.mark.parametrize("version", ["5.5.1", "7.0"])
def test_parse_export_parse_roundtrip_is_isomorphic(
    fixture: str, version: str
) -> None:
    original = parse_gedcom(_read(fixture))
    view = view_from_document(original)
    exported = export_subgraph(view, version)
    reparsed = parse_gedcom(exported)

    assert reparsed.version == version
    assert normalized_graph(reparsed) == normalized_graph(original)
    assert reparsed.warnings == []


@pytest.mark.parametrize("version", ["5.5.1", "7.0"])
def test_export_header_version_and_line_endings(version: str) -> None:
    document = parse_gedcom(_read("familia_70.ged"))
    exported = export_subgraph(view_from_document(document), version)

    lines = exported.splitlines()
    assert lines[:6] == [
        "0 HEAD",
        "1 SOUR TREE",
        "1 GEDC",
        f"2 VERS {version}",
        "2 FORM LINEAGE-LINKED",
        "1 CHAR UTF-8",
    ] if version == "5.5.1" else [
        "0 HEAD",
        "1 SOUR TREE",
        "1 GEDC",
        f"2 VERS {version}",
        "1 CHAR UTF-8",
    ]
    assert lines[-1] == "0 TRLR"
    assert "\r" not in exported
    assert exported.endswith("\n")
    assert ("2 FORM LINEAGE-LINKED" in exported) is (version == "5.5.1")


def test_export_preserves_raw_dates_places_notes_and_special_characters() -> None:
    document = parse_gedcom(_read("especiales.ged"))
    exported = export_subgraph(view_from_document(document), "5.5.1")

    assert "1 NAME Nicolás Muñoz" in exported
    assert "2 DATE ABT 1940" in exported
    assert "2 DATE 12 MAY 1900" in exported
    assert "2 DATE BET 1900 AND 1800" in exported
    assert "1 SEX U" in exported
    assert "1 NOTE Primera línea\n2 CONT Segunda líneay concatenada" in exported
    assert "1 NAME Sin nombre" in exported


def test_export_cleans_control_characters_and_blank_note_lines() -> None:
    tree = Tree(id=uuid4(), name="T", created_at=NOW, updated_at=NOW)
    person = Person.create(
        tree.id,
        "Ana\nMaría\tLópez\x00",
        gender=Gender.FEMALE,
        birth_date=FuzzyDate.parse("ABT 1900"),
        birth_place="Santa\r\nFe",
        notes="Línea 1\n\nLínea 3\x01",
        now=NOW,
    )
    view = SubgraphView(tree=tree, persons=[person], unions=[], links=[])
    exported = export_subgraph(view, "5.5.1")

    assert "1 NAME Ana María López" in exported
    assert "2 PLAC Santa Fe" in exported
    assert "1 NOTE Línea 1\n2 CONT\n2 CONT Línea 3_" in exported
    reparsed = parse_gedcom(exported)
    assert reparsed.persons[0].notes == "Línea 1\n\nLínea 3_"


def test_export_family_partner_role_assignment() -> None:
    tree = Tree(id=uuid4(), name="T", created_at=NOW, updated_at=NOW)

    def make(name: str, gender: Gender) -> Person:
        return Person.create(tree.id, name, gender=gender, now=NOW)

    male = make("M", Gender.MALE)
    female = make("F", Gender.FEMALE)
    female2 = make("F2", Gender.FEMALE)
    unknown = make("U", Gender.UNKNOWN)
    other = make("O", Gender.OTHER)
    child = make("C", Gender.UNKNOWN)
    persons = [male, female, female2, unknown, other, child]
    unions = [
        Union.create(tree.id, partners=[male.id], children=[child.id], now=NOW),
        Union.create(tree.id, partners=[female.id], children=[child.id], now=NOW),
        Union.create(tree.id, partners=[unknown.id], children=[child.id], now=NOW),
        Union.create(tree.id, partners=[other.id], now=NOW),
        Union.create(tree.id, partners=[female.id, male.id], now=NOW),
        Union.create(tree.id, partners=[male.id, female.id], now=NOW),
        Union.create(tree.id, partners=[male.id, unknown.id], now=NOW),
        Union.create(tree.id, partners=[female.id, female2.id], now=NOW),
        Union.create(tree.id, partners=[], children=[child.id], now=NOW),
        Union.create(tree.id, partners=[male.id], children=[child.id], now=NOW),
    ]
    # Replace the last union's child reference with a nonexistent person to
    # exercise exporter filtering? Union validation forbids unknown members, so
    # simply verify the valid unions above.
    view = SubgraphView(tree=tree, persons=persons, unions=unions, links=[])
    exported = export_subgraph(view, "7.0")
    reparsed = parse_gedcom(exported)
    by_xref = {person.xref: person.display_name for person in reparsed.persons}
    families = {family.xref: family for family in reparsed.families}

    assert [by_xref[x] for x in families["@F1@"].partner_xrefs] == ["M"]
    assert families["@F1@"].child_xrefs and by_xref[families["@F1@"].child_xrefs[0]] == "C"
    assert [by_xref[x] for x in families["@F2@"].partner_xrefs] == ["F"]
    assert [by_xref[x] for x in families["@F3@"].partner_xrefs] == ["U"]
    assert [by_xref[x] for x in families["@F4@"].partner_xrefs] == ["O"]
    assert {by_xref[x] for x in families["@F5@"].partner_xrefs} == {"M", "F"}
    assert {by_xref[x] for x in families["@F6@"].partner_xrefs} == {"M", "F"}
    assert {by_xref[x] for x in families["@F7@"].partner_xrefs} == {"M", "U"}
    assert {by_xref[x] for x in families["@F8@"].partner_xrefs} == {"F", "F2"}
    assert families["@F9@"].partner_xrefs == []
    assert len(families["@F9@"].child_xrefs) == 1


def test_export_rejects_unsupported_version() -> None:
    doc = parse_gedcom(_read("familia_70.ged"))
    with pytest.raises(ValidationError) as exc_info:
        export_subgraph(view_from_document(doc), "5.5")
    assert exc_info.value.code == "invalid_gedcom_version"


def test_export_skips_empty_events_and_missing_notes() -> None:
    tree = Tree(id=uuid4(), name="T", created_at=NOW, updated_at=NOW)
    person = Person.create(
        tree.id,
        "Sin fechas",
        birth_place="Sólo lugar",
        death_place="Otro lugar",
        now=NOW,
    )
    view = SubgraphView(tree=tree, persons=[person], unions=[], links=[])
    exported = export_subgraph(view, "5.5.1")
    assert "1 BIRT\n2 PLAC Sólo lugar" in exported
    assert "1 DEAT\n2 PLAC Otro lugar" in exported
    assert "2 DATE" not in exported
    assert "1 NOTE" not in exported
    reparsed = parse_gedcom(exported)
    assert reparsed.persons[0].birth_date is None
    assert reparsed.persons[0].death_date is None
    assert reparsed.persons[0].notes is None


def test_export_handles_union_without_partners_and_empty_notes() -> None:
    tree = Tree(id=uuid4(), name="T", created_at=NOW, updated_at=NOW)
    child = Person.create(tree.id, "Hijo", notes="", now=NOW)
    union = Union.create(tree.id, partners=[], children=[child.id], now=NOW)
    view = SubgraphView(tree=tree, persons=[child], unions=[union], links=[])
    exported = export_subgraph(view, "5.5.1")
    assert "0 @F1@ FAM\n1 CHIL @I1@" in exported
    assert "1 NOTE\n" in exported
    reparsed = parse_gedcom(exported)
    assert reparsed.persons[0].notes == ""
    assert reparsed.families[0].partner_xrefs == []
    assert reparsed.families[0].child_xrefs == ["@I1@"]


def test_export_with_invalid_unicode_control_and_trailing_newline() -> None:
    tree = Tree(id=uuid4(), name="T", created_at=NOW, updated_at=NOW)
    person = Person.create(tree.id, "A\x1fB", now=NOW)
    view = SubgraphView(tree=tree, persons=[person], unions=[], links=[])
    exported = export_subgraph(view, "7.0")
    assert "1 NAME A B" in exported
    assert "1 CHAR UTF-8" in exported


def test_roundtrip_single_parent_and_multiple_unions() -> None:
    tree = Tree(
        id=uuid4(),
        name="Familia",
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        updated_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    parent = Person.create(tree.id, "Madre", gender=Gender.FEMALE, now=NOW)
    a = Person.create(tree.id, "Hija A", gender=Gender.FEMALE, now=NOW)
    b = Person.create(tree.id, "Hijo B", gender=Gender.MALE, now=NOW)
    spouse = Person.create(tree.id, "Pareja", gender=Gender.MALE, now=NOW)
    unions = [
        Union.create(tree.id, partners=[parent.id], children=[a.id, b.id], now=NOW),
        Union.create(tree.id, partners=[parent.id, spouse.id], children=[a.id], now=NOW),
        Union.create(tree.id, partners=[spouse.id], children=[b.id], now=NOW),
    ]
    view = SubgraphView(
        tree=tree,
        persons=[parent, a, b, spouse],
        unions=unions,
        links=[],
    )
    exported = export_subgraph(view, "7.0")
    reparsed = parse_gedcom(exported)
    by_xref = {person.xref: person for person in reparsed.persons}
    family_sets = [
        (
            {by_xref[x].display_name for x in family.partner_xrefs},
            {by_xref[x].display_name for x in family.child_xrefs},
        )
        for family in reparsed.families
    ]
    assert family_sets == [
        ({"Madre"}, {"Hija A", "Hijo B"}),
        ({"Madre", "Pareja"}, {"Hija A"}),
        ({"Pareja"}, {"Hijo B"}),
    ]
