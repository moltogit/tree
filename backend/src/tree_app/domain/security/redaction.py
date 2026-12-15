"""Living-person redaction policy (Strategy pattern).

The policy is deliberately pure: it receives domain ``Person`` entities and
returns copies with sensitive profile fields stripped. It never mutates the
input entity and never touches persistence.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date
from uuid import UUID

from tree_app.domain.entities.person import Person


@dataclass(frozen=True, slots=True)
class LivingPersonRedactionPolicy:
    """Configurable strategy deciding which people must be redacted.

    A person is considered living using the conservative estimate provided by
    ``Person.is_living`` (a known death date means deceased; otherwise unknown
    or recent enough birth years are treated as living). Living people have
    their genealogical profile fields removed while preserving identity,
    canvas placement and timestamps.
    """

    age_years: int = 100
    as_of: date | None = None

    def should_redact(self, person: Person) -> bool:
        """Whether ``person`` must be redacted under this policy."""
        return person.is_living(self.age_years, self.as_of)

    def redact_person(self, person: Person) -> tuple[Person, bool]:
        """Return ``(person_or_redacted_copy, was_redacted)``."""
        if not self.should_redact(person):
            return person, False
        redacted = replace(
            person,
            birth_date=None,
            death_date=None,
            birth_place=None,
            death_place=None,
            notes=None,
        )
        return redacted, True

    def redact_persons(
        self, persons: Iterable[Person]
    ) -> tuple[list[Person], list[UUID]]:
        """Redact a collection of people, returning copies and redacted ids."""
        redacted_persons: list[Person] = []
        redacted_ids: list[UUID] = []
        for person in persons:
            redacted, was_redacted = self.redact_person(person)
            redacted_persons.append(redacted)
            if was_redacted:
                redacted_ids.append(person.id)
        return redacted_persons, redacted_ids

    def redact_subgraph(
        self, persons: Iterable[Person]
    ) -> tuple[list[Person], list[UUID]]:
        """Alias for ``redact_persons`` used when redacting a subgraph view."""
        return self.redact_persons(persons)
