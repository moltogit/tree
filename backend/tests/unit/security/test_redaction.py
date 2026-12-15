"""Unit tests for the living-person redaction strategy."""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import uuid4

from tree_app.domain import FuzzyDate, Gender, Person, Point
from tree_app.domain.security import LivingPersonRedactionPolicy

NOW = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)
TREE_ID = uuid4()


def _person(
    *,
    birth: str | None = "1990",
    death: str | None = None,
    display_name: str = "Ana",
) -> Person:
    return Person.create(
        TREE_ID,
        display_name,
        gender=Gender.FEMALE,
        birth_date=FuzzyDate.parse(birth) if birth is not None else None,
        death_date=FuzzyDate.parse(death) if death is not None else None,
        birth_place="Rosario",
        death_place="Santa Fe",
        notes="privado",
        position=Point(1.0, 2.0),
        now=NOW,
    )


def test_living_person_is_redacted_and_keeps_identity_fields() -> None:
    person = _person()
    policy = LivingPersonRedactionPolicy(age_years=100, as_of=date(2026, 6, 15))

    assert policy.should_redact(person) is True

    redacted, was_redacted = policy.redact_person(person)

    assert was_redacted is True
    assert redacted is not person
    assert redacted.birth_date is None
    assert redacted.death_date is None
    assert redacted.birth_place is None
    assert redacted.death_place is None
    assert redacted.notes is None
    assert redacted.id == person.id
    assert redacted.tree_id == person.tree_id
    assert redacted.display_name == person.display_name
    assert redacted.gender == person.gender
    assert redacted.position == person.position
    assert redacted.created_at == person.created_at
    assert redacted.updated_at == person.updated_at
    # The original entity is never mutated.
    assert person.birth_place == "Rosario"
    assert person.notes == "privado"


def test_deceased_person_is_never_redacted() -> None:
    person = _person(birth="1940", death="2020")
    policy = LivingPersonRedactionPolicy(age_years=100, as_of=date(2026, 6, 15))

    assert policy.should_redact(person) is False
    redacted, was_redacted = policy.redact_person(person)
    assert was_redacted is False
    assert redacted is person
    assert redacted.birth_place == "Rosario"


def test_unknown_birth_date_without_death_is_treated_as_living() -> None:
    person = _person(birth=None)
    policy = LivingPersonRedactionPolicy()

    assert policy.should_redact(person) is True
    redacted, was_redacted = policy.redact_person(person)
    assert was_redacted is True
    assert redacted.birth_date is None
    assert redacted.birth_place is None


def test_age_threshold_and_as_of_reference() -> None:
    old = _person(birth="1920")
    recent = _person(birth="1930")
    policy = LivingPersonRedactionPolicy(age_years=100, as_of=date(2026, 1, 1))

    # 1920 > 2026 - 100 (1926) is false -> conservatively considered deceased.
    assert policy.should_redact(old) is False
    assert policy.should_redact(recent) is True

    # A stricter age threshold changes the estimate.
    strict = LivingPersonRedactionPolicy(age_years=50, as_of=date(2026, 1, 1))
    assert strict.should_redact(_person(birth="1980")) is True
    assert strict.should_redact(_person(birth="1970")) is False

    # The as_of date determines the threshold year.
    future = LivingPersonRedactionPolicy(age_years=50, as_of=date(2030, 1, 1))
    assert future.should_redact(_person(birth="1980")) is False


def test_redact_persons_returns_redacted_ids_only_for_living() -> None:
    living_a = _person(display_name="Viva A")
    living_b = _person(birth=None, display_name="Viva B")
    deceased = _person(birth="1900", death="1980", display_name="Finada")
    policy = LivingPersonRedactionPolicy(age_years=100, as_of=date(2026, 1, 1))

    redacted_persons, redacted_ids = policy.redact_persons(
        [living_a, deceased, living_b]
    )

    assert len(redacted_persons) == 3
    assert redacted_ids == [living_a.id, living_b.id]
    assert redacted_persons[0].notes is None
    assert redacted_persons[1].notes == "privado"
    assert redacted_persons[2].birth_place is None

    persons_alias, ids_alias = policy.redact_subgraph([living_a, deceased])
    assert ids_alias == [living_a.id]
    assert persons_alias[0].birth_place is None
