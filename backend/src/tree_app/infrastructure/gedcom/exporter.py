"""GEDCOM 5.5.1 / 7.0 exporter for a tree subgraph."""

from __future__ import annotations

from uuid import UUID

from tree_app.application.dto import SubgraphView
from tree_app.domain.entities.person import Person
from tree_app.domain.entities.union import Union
from tree_app.domain.errors import ValidationError
from tree_app.domain.value_objects.person_values import Gender

SUPPORTED_VERSIONS = frozenset({"5.5.1", "7.0"})


def _clean_single_line(value: str) -> str:
    cleaned = "".join(
        " "
        if ch in {"\r", "\n", "\x7f"}
        or (ord(ch) < 32 and ch != "\t")
        else ch
        for ch in value
    )
    return " ".join(cleaned.split())


def _clean_text_lines(value: str) -> list[str]:
    normalized = value.replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    for line in normalized.split("\n"):
        cleaned = "".join(
            "_"
            if (ord(ch) < 32 and ch != "\t") or ord(ch) == 127
            else ch
            for ch in line
        )
        lines.append(cleaned)
    return lines or [""]


def _sex_code(gender: Gender) -> str:
    if gender is Gender.MALE:
        return "M"
    if gender is Gender.FEMALE:
        return "F"
    return "U"


def _append_event(
    lines: list[str], tag: str, *, raw_date: str | None, place: str | None
) -> None:
    if raw_date is None and place is None:
        return
    lines.append(f"1 {tag}")
    if raw_date is not None:
        lines.append(f"2 DATE {_clean_single_line(raw_date)}")
    if place is not None:
        lines.append(f"2 PLAC {_clean_single_line(place)}")


def _append_person(lines: list[str], person: Person, xref: str) -> None:
    lines.append(f"0 {xref} INDI")
    lines.append(f"1 NAME {_clean_single_line(person.display_name)}")
    lines.append(f"1 SEX {_sex_code(person.gender)}")
    _append_event(
        lines,
        "BIRT",
        raw_date=(
            person.birth_date.raw if person.birth_date is not None else None
        ),
        place=person.birth_place,
    )
    _append_event(
        lines,
        "DEAT",
        raw_date=(
            person.death_date.raw if person.death_date is not None else None
        ),
        place=person.death_place,
    )
    if person.notes is not None:
        note_lines = _clean_text_lines(person.notes)
        first = note_lines[0]
        lines.append(f"1 NOTE {first}" if first else "1 NOTE")
        for continuation in note_lines[1:]:
            lines.append(
                f"2 CONT {continuation}" if continuation else "2 CONT"
            )


def _family_roles(union: Union, persons_by_id: dict[UUID, Person]) -> tuple[
    UUID | None, UUID | None
]:
    partners = list(union.partners)
    if not partners:
        return None, None
    if len(partners) == 1:
        partner = partners[0]
        person = persons_by_id.get(partner)
        if person is not None and person.gender is Gender.FEMALE:
            return None, partner
        return partner, None
    first, second = partners[0], partners[1]
    first_person = persons_by_id.get(first)
    second_person = persons_by_id.get(second)
    first_female = (
        first_person is not None and first_person.gender is Gender.FEMALE
    )
    second_female = (
        second_person is not None and second_person.gender is Gender.FEMALE
    )
    if first_female and not second_female:
        return second, first
    if second_female and not first_female:
        return first, second
    return first, second


def _append_family(
    lines: list[str],
    union: Union,
    xref: str,
    person_xrefs: dict[UUID, str],
    persons_by_id: dict[UUID, Person],
) -> None:
    lines.append(f"0 {xref} FAM")
    husband, wife = _family_roles(union, persons_by_id)
    if husband is not None and husband in person_xrefs:
        lines.append(f"1 HUSB {person_xrefs[husband]}")
    if wife is not None and wife in person_xrefs:
        lines.append(f"1 WIFE {person_xrefs[wife]}")
    for child_id in union.children:
        if child_id in person_xrefs:
            lines.append(f"1 CHIL {person_xrefs[child_id]}")


def export_subgraph(view: SubgraphView, version: str) -> str:
    """Serialize a ``SubgraphView`` to GEDCOM text for ``version``."""
    if version not in SUPPORTED_VERSIONS:
        raise ValidationError(
            "version must be one of 5.5.1 or 7.0", code="invalid_gedcom_version"
        )
    lines: list[str] = ["0 HEAD", "1 SOUR TREE", "1 GEDC", f"2 VERS {version}"]
    if version == "5.5.1":
        lines.append("2 FORM LINEAGE-LINKED")
    lines.extend(["1 CHAR UTF-8"])

    persons_by_id = {person.id: person for person in view.persons}
    person_xrefs: dict[UUID, str] = {}
    for index, person in enumerate(view.persons, start=1):
        xref = f"@I{index}@"
        person_xrefs[person.id] = xref
        _append_person(lines, person, xref)

    for index, union in enumerate(view.unions, start=1):
        _append_family(
            lines,
            union,
            f"@F{index}@",
            person_xrefs,
            persons_by_id,
        )

    lines.append("0 TRLR")
    return "\n".join(lines) + "\n"
