"""Pure origins aggregation by normalized birth place."""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from tree_app.domain.entities.person import Person


@dataclass(frozen=True, slots=True)
class OriginAggregateResult:
    """People sharing one normalized birth place."""

    place: str
    count: int
    person_ids: list[UUID]


@dataclass(frozen=True, slots=True)
class OriginsResult:
    """Origins aggregation plus the number of distinct people with a place."""

    origins: list[OriginAggregateResult]
    total_persons_with_place: int


def _collapse_whitespace(value: str) -> str:
    return " ".join(value.split())


def _normalize_place_key(value: str) -> str:
    """Normalize accents, case and whitespace for grouping places."""
    decomposed = unicodedata.normalize("NFD", _collapse_whitespace(value))
    without_accents = "".join(
        character
        for character in decomposed
        if unicodedata.category(character) != "Mn"
    )
    return without_accents.casefold()


def aggregate_origins(persons: Iterable[Person]) -> OriginsResult:
    """Group people by ``birth_place`` ignoring accents, case and spacing.

    The display label is the first non-empty trimmed/collapsed value seen for
    each normalized key. People without a birth place are ignored. Duplicate
    person ids are counted once (first occurrence wins).
    """
    seen_person_ids: set[UUID] = set()
    groups: dict[str, list[UUID]] = {}
    display_places: dict[str, str] = {}
    for person in persons:
        if person.id in seen_person_ids:
            continue
        seen_person_ids.add(person.id)
        raw_place = person.birth_place
        if raw_place is None:
            continue
        display = _collapse_whitespace(raw_place)
        if not display:
            continue
        key = _normalize_place_key(display)
        display_places.setdefault(key, display)
        groups.setdefault(key, []).append(person.id)

    origins = [
        OriginAggregateResult(
            place=display_places[key],
            count=len(person_ids),
            person_ids=sorted(person_ids, key=str),
        )
        for key, person_ids in groups.items()
    ]
    origins.sort(key=lambda item: (-item.count, item.place.casefold(), item.place))
    total_persons = sum(origin.count for origin in origins)
    return OriginsResult(
        origins=origins,
        total_persons_with_place=total_persons,
    )
