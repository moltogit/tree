"""Tolerant GEDCOM 5.5.1 / 7.0 parser (standard library only).

The parser turns GEDCOM text into the typed intermediate model defined in
``models.py``. It never touches the database and degrades gracefully on
malformed lines or dangling references, collecting human-readable warnings.
Structural input problems (oversized payloads or documents without records /
individuals) raise ``ValidationError`` with a machine-readable code.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from tree_app.domain.errors import ValidationError
from tree_app.domain.value_objects.fuzzy_date import FuzzyDate
from tree_app.domain.value_objects.person_values import (
    DEFAULT_DISPLAY_NAME,
    Gender,
)
from tree_app.infrastructure.gedcom.models import (
    GedcomDocument,
    GedcomFamily,
    GedcomPerson,
)

MAX_GEDCOM_BYTES = 5 * 1024 * 1024
MAX_GEDCOM_LINES = 100_000
MAX_FAMILY_PARTNERS = 2

_LINE_RE = re.compile(
    r"^[ \t]*(?P<level>\d+)[ \t]+"
    r"(?:(?P<xref>@[^@\s]+@)[ \t]+)?"
    r"(?P<tag>[A-Za-z0-9_]+)"
    r"(?:[ \t](?P<value>.*))?$"
)
_XREF_RE = re.compile(r"^@[^@\s]+@$")


@dataclass(frozen=True, slots=True)
class _ParsedLine:
    line_no: int
    level: int
    xref: str | None
    tag: str
    value: str


def _invalid(message: str) -> ValidationError:
    return ValidationError(message, code="invalid_gedcom")


def _clean_name(value: str) -> str:
    without_slashes = value.replace("/", " ")
    collapsed = " ".join(without_slashes.split())
    return collapsed if collapsed else DEFAULT_DISPLAY_NAME


def _clean_place(value: str) -> str | None:
    normalized = value.strip()
    return normalized if normalized else None


def _parse_date(value: str, *, line_no: int, warnings: list[str]) -> FuzzyDate | None:
    raw = " ".join(value.split())
    if not raw:
        return None
    try:
        return FuzzyDate.parse(raw)
    except ValidationError:
        warnings.append(
            f"Línea {line_no}: fecha GEDCOM inválida o demasiado larga (se ignora)"
        )
        return None


def _parse_xref(value: str, *, line_no: int, warnings: list[str]) -> str | None:
    token = value.strip()
    if not _XREF_RE.fullmatch(token):
        warnings.append(f"Línea {line_no}: referencia GEDCOM inválida {token!r}")
        return None
    return token


def _resolve_families(
    families: list[GedcomFamily],
    known_person_xrefs: set[str],
    warnings: list[str],
) -> list[GedcomFamily]:
    resolved: list[GedcomFamily] = []
    for family in families:
        partners: list[str] = []
        for partner_xref in family.partner_xrefs:
            if partner_xref not in known_person_xrefs:
                warnings.append(
                    f"Familia {family.xref}: pareja {partner_xref} no existe (se ignora)"
                )
                continue
            if partner_xref not in partners:
                partners.append(partner_xref)

        children: list[str] = []
        for child_xref in family.child_xrefs:
            if child_xref not in known_person_xrefs:
                warnings.append(
                    f"Familia {family.xref}: hijo/a {child_xref} no existe (se ignora)"
                )
                continue
            if child_xref not in children:
                children.append(child_xref)

        overlap = set(partners) & set(children)
        if overlap:
            warnings.append(
                f"Familia {family.xref}: persona en pareja e hijo/a a la vez "
                f"({', '.join(sorted(overlap))}); se descarta como hijo/a"
            )
            children = [child for child in children if child not in overlap]

        if not partners and not children:
            warnings.append(
                f"Familia {family.xref}: sin miembros válidos (se omite)"
            )
            continue
        resolved.append(
            GedcomFamily(
                xref=family.xref,
                partner_xrefs=partners,
                child_xrefs=children,
            )
        )
    return resolved


def parse_gedcom(text: str) -> GedcomDocument:
    """Parse GEDCOM text into a typed document with warnings.

    Raises:
        ValidationError: ``invalid_gedcom`` for oversized/unparseable payloads
            and ``empty_gedcom`` when the document has no individuals.
    """
    if not isinstance(text, str):
        raise _invalid("GEDCOM payload must be text")
    if text.startswith("\ufeff"):
        text = text[1:]
    if len(text.encode("utf-8")) > MAX_GEDCOM_BYTES:
        raise _invalid(
            f"GEDCOM payload exceeds {MAX_GEDCOM_BYTES // (1024 * 1024)} MB"
        )
    raw_lines = text.splitlines()
    if len(raw_lines) > MAX_GEDCOM_LINES:
        raise _invalid(
            f"GEDCOM payload exceeds {MAX_GEDCOM_LINES} lines"
        )

    warnings: list[str] = []
    persons: list[GedcomPerson] = []
    persons_by_xref: dict[str, GedcomPerson] = {}
    families: list[GedcomFamily] = []
    seen_xrefs: dict[str, str] = {}

    version = ""
    saw_record = False
    previous_level = 0

    current_record_type: str | None = None
    current_person: GedcomPerson | None = None
    current_family: GedcomFamily | None = None
    current_context: str | None = None
    name_seen = False

    for line_no, raw_line in enumerate(raw_lines, start=1):
        if not raw_line.strip():
            continue
        match = _LINE_RE.match(raw_line)
        if match is None:
            warnings.append(
                f"Línea {line_no}: línea GEDCOM malformada (se ignora)"
            )
            continue
        parsed = _ParsedLine(
            line_no=line_no,
            level=int(match.group("level")),
            xref=match.group("xref"),
            tag=match.group("tag").upper(),
            value=match.group("value") or "",
        )
        if parsed.level > previous_level + 1:
            warnings.append(
                f"Línea {line_no}: salto de nivel GEDCOM inválido "
                f"({previous_level} -> {parsed.level}; se ignora)"
            )
            continue
        previous_level = parsed.level

        if parsed.level == 0:
            saw_record = True
            current_person = None
            current_family = None
            current_context = None
            name_seen = False
            tag = parsed.tag
            if tag in {"INDI", "FAM"}:
                xref = parsed.xref
                if xref is None:
                    warnings.append(
                        f"Línea {line_no}: registro {tag} sin xref (se ignora)"
                    )
                    current_record_type = None
                    continue
                if xref in seen_xrefs:
                    warnings.append(
                        f"Línea {line_no}: xref duplicado {xref} (se ignora)"
                    )
                    current_record_type = None
                    continue
                seen_xrefs[xref] = tag
                current_record_type = tag
                if tag == "INDI":
                    person = GedcomPerson(
                        xref=xref, display_name=DEFAULT_DISPLAY_NAME
                    )
                    persons.append(person)
                    persons_by_xref[xref] = person
                    current_person = person
                else:
                    family = GedcomFamily(xref=xref)
                    families.append(family)
                    current_family = family
            else:
                current_record_type = tag
                if tag in {"HEAD", "TRLR"}:
                    pass
                elif parsed.xref is not None and parsed.xref in seen_xrefs:
                    warnings.append(
                        f"Línea {line_no}: xref duplicado {parsed.xref} (se ignora)"
                    )
            continue

        if current_record_type is None:
            warnings.append(
                f"Línea {line_no}: contenido fuera de un registro GEDCOM "
                "(se ignora)"
            )
            continue

        if current_record_type == "HEAD":
            if parsed.level == 1:
                current_context = parsed.tag
            elif (
                parsed.level == 2
                and parsed.tag == "VERS"
                and current_context == "GEDC"
            ):
                candidate = parsed.value.strip()
                if candidate:
                    version = candidate
            continue

        if current_person is not None:
            person = current_person
            if parsed.level == 1:
                current_context = parsed.tag
                if parsed.tag == "NAME":
                    if not name_seen:
                        person.display_name = _clean_name(parsed.value)
                        name_seen = True
                elif parsed.tag == "SEX":
                    value = parsed.value.strip().upper()
                    if value == "M":
                        person.gender = Gender.MALE
                    elif value == "F":
                        person.gender = Gender.FEMALE
                    else:
                        person.gender = Gender.UNKNOWN
                elif parsed.tag == "NOTE":
                    note = parsed.value.strip()
                    if person.notes is None:
                        person.notes = note
                    else:
                        person.notes = f"{person.notes}\n{note}"
                # BIRT/DEAT only need to be remembered as the current context.
            elif parsed.level == 2:
                if current_context == "NOTE" and parsed.tag in {"CONT", "CONC"}:
                    continuation = parsed.value.strip()
                    existing = person.notes if person.notes is not None else ""
                    if parsed.tag == "CONT":
                        person.notes = f"{existing}\n{continuation}"
                    else:
                        person.notes = f"{existing}{continuation}"
                elif current_context in {"BIRT", "DEAT"}:
                    if parsed.tag == "DATE":
                        parsed_date = _parse_date(
                            parsed.value,
                            line_no=line_no,
                            warnings=warnings,
                        )
                        if parsed_date is not None:
                            if current_context == "BIRT":
                                person.birth_date = parsed_date
                            else:
                                person.death_date = parsed_date
                    elif parsed.tag == "PLAC":
                        place = _clean_place(parsed.value)
                        if current_context == "BIRT":
                            person.birth_place = place
                        else:
                            person.death_place = place
            continue

        if current_family is not None:
            family = current_family
            if parsed.level == 1:
                current_context = parsed.tag
                if parsed.tag in {"HUSB", "WIFE"}:
                    xref = _parse_xref(
                        parsed.value, line_no=line_no, warnings=warnings
                    )
                    if xref is None:
                        continue
                    if xref in family.partner_xrefs:
                        warnings.append(
                            f"Línea {line_no}: pareja duplicada {xref} en "
                            f"familia {family.xref} (se ignora)"
                        )
                        continue
                    if len(family.partner_xrefs) >= MAX_FAMILY_PARTNERS:
                        warnings.append(
                            f"Línea {line_no}: familia {family.xref} tiene más "
                            "de dos parejas; se omite la extra"
                        )
                        continue
                    family.partner_xrefs.append(xref)
                elif parsed.tag == "CHIL":
                    xref = _parse_xref(
                        parsed.value, line_no=line_no, warnings=warnings
                    )
                    if xref is None:
                        continue
                    if xref in family.child_xrefs:
                        warnings.append(
                            f"Línea {line_no}: hijo/a duplicado/a {xref} en "
                            f"familia {family.xref} (se ignora)"
                        )
                        continue
                    family.child_xrefs.append(xref)
            continue

        # Unknown level-0 record types ignore nested content silently.

    if not saw_record:
        raise _invalid("GEDCOM payload contains no records")
    if not persons:
        raise ValidationError(
            "GEDCOM document contains no individuals", code="empty_gedcom"
        )

    resolved_families = _resolve_families(
        families, set(persons_by_xref), warnings
    )
    return GedcomDocument(
        version=version or "5.5.1",
        persons=persons,
        families=resolved_families,
        warnings=warnings,
    )
