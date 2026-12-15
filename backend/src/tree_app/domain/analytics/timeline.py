"""Pure chronological timeline builder for a tree's persons."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from tree_app.domain.entities.person import Person

TimelineEventType = Literal["birth", "death"]


@dataclass(frozen=True, slots=True)
class TimelineEventResult:
    """One chronological event derived from a person's fuzzy dates."""

    id: str
    person_id: UUID
    person_name: str
    type: TimelineEventType
    date_raw: str
    year: int | None
    place: str | None
    label: str


def _event(
    person: Person,
    *,
    kind: TimelineEventType,
    date_raw: str,
    year: int | None,
    place: str | None,
    label: str,
) -> TimelineEventResult:
    return TimelineEventResult(
        id=f"{kind}:{person.id}",
        person_id=person.id,
        person_name=person.display_name,
        type=kind,
        date_raw=date_raw,
        year=year,
        place=place,
        label=label,
    )


def _sort_key(
    event: TimelineEventResult,
) -> tuple[bool, int, str, int, str, str]:
    type_order = 0 if event.type == "birth" else 1
    return (
        event.year is None,
        event.year if event.year is not None else 0,
        event.date_raw,
        type_order,
        event.person_name,
        event.id,
    )


def build_timeline(persons: Iterable[Person]) -> list[TimelineEventResult]:
    """Build a deterministic chronological list of births and deaths.

    Known years come first in ascending order; events with an unknown year go
    to the end. Ties are broken by ``date_raw``, type (birth before death),
    person name and event id.
    """
    events: list[TimelineEventResult] = []
    for person in persons:
        if person.birth_date is not None:
            birth = person.birth_date
            year = birth.year if birth.year is not None else birth.end_year
            events.append(
                _event(
                    person,
                    kind="birth",
                    date_raw=birth.raw,
                    year=year,
                    place=person.birth_place,
                    label=f"Nacimiento de {person.display_name}",
                )
            )
        if person.death_date is not None:
            death = person.death_date
            year = death.year if death.year is not None else death.end_year
            events.append(
                _event(
                    person,
                    kind="death",
                    date_raw=death.raw,
                    year=year,
                    place=person.death_place,
                    label=f"Fallecimiento de {person.display_name}",
                )
            )
    events.sort(key=_sort_key)
    return events
