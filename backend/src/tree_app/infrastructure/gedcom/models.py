"""Intermediate typed model for parsed GEDCOM documents."""

from __future__ import annotations

from dataclasses import dataclass, field

from tree_app.domain.value_objects.fuzzy_date import FuzzyDate
from tree_app.domain.value_objects.person_values import Gender


@dataclass(slots=True)
class GedcomPerson:
    """A person record decoded from a GEDCOM ``INDI`` entry."""

    xref: str
    display_name: str
    gender: Gender = Gender.UNKNOWN
    birth_date: FuzzyDate | None = None
    death_date: FuzzyDate | None = None
    birth_place: str | None = None
    death_place: str | None = None
    notes: str | None = None


@dataclass(slots=True)
class GedcomFamily:
    """A family record decoded from a GEDCOM ``FAM`` entry."""

    xref: str
    partner_xrefs: list[str] = field(default_factory=list)
    child_xrefs: list[str] = field(default_factory=list)


@dataclass(slots=True)
class GedcomDocument:
    """Result of parsing a GEDCOM payload."""

    version: str
    persons: list[GedcomPerson] = field(default_factory=list)
    families: list[GedcomFamily] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
