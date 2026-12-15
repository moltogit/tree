from datetime import UTC, date, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from tree_app.domain import (
    DEFAULT_DISPLAY_NAME,
    FuzzyDate,
    FuzzyDatePrecision,
    FuzzyDateQualifier,
    Gender,
    Person,
    Point,
    ValidationError,
)


def test_person_create_defaults_and_ids() -> None:
    tree_id = uuid4()
    person_id = uuid4()
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    person = Person.create(tree_id, now=now, person_id=person_id)
    assert person.id == person_id
    assert person.tree_id == tree_id
    assert person.display_name == DEFAULT_DISPLAY_NAME
    assert person.gender is Gender.UNKNOWN
    assert person.birth_date is None
    assert person.death_date is None
    assert person.birth_place is None
    assert person.death_place is None
    assert person.notes is None
    assert person.position is None
    assert person.created_at == now
    assert person.updated_at == now

    blank = Person.create(tree_id, "   ")
    assert blank.display_name == DEFAULT_DISPLAY_NAME
    assert blank.created_at.tzinfo is UTC


def test_person_create_full_profile_normalizes() -> None:
    tree_id = uuid4()
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone(timedelta(hours=-3)))
    position = Point(10.0, 20.0)
    person = Person.create(
        tree_id,
        "  Ana Pérez  ",
        gender=Gender.FEMALE,
        birth_date=FuzzyDate.parse("1900"),
        death_date=FuzzyDate.parse("1980"),
        birth_place="  Buenos Aires  ",
        death_place="  Córdoba ",
        notes="  notas  ",
        position=position,
        now=now,
    )
    assert person.display_name == "Ana Pérez"
    assert person.gender is Gender.FEMALE
    assert person.birth_place == "Buenos Aires"
    assert person.death_place == "Córdoba"
    assert person.notes == "notas"
    assert person.position == position
    assert person.created_at == datetime(2026, 1, 1, 15, 0, tzinfo=UTC)
    assert person.updated_at == person.created_at


def test_person_validation_rules() -> None:
    tree_id = uuid4()
    now = datetime(2026, 1, 1, tzinfo=UTC)
    with pytest.raises(ValidationError):
        Person.create(tree_id, "x" * 201, now=now)
    with pytest.raises(ValidationError):
        Person.create(tree_id, birth_place="x" * 201, now=now)
    with pytest.raises(ValidationError):
        Person.create(tree_id, death_place="x" * 201, now=now)
    with pytest.raises(ValidationError):
        Person.create(tree_id, notes="x" * 10001, now=now)
    assert Person.create(tree_id, "x" * 200, now=now).display_name == "x" * 200
    assert Person.create(tree_id, birth_place="x" * 200, now=now).birth_place == "x" * 200
    assert Person.create(tree_id, notes="x" * 10000, now=now).notes == "x" * 10000

    with pytest.raises(ValidationError):
        Person(
            id=uuid4(),
            tree_id=tree_id,
            display_name="   ",
            created_at=now,
            updated_at=now,
        )
    naive = datetime(2026, 1, 1, 1, 2)
    direct = Person(
        id=uuid4(),
        tree_id=tree_id,
        display_name=" Sol ",
        created_at=naive,
        updated_at=naive,
    )
    assert direct.display_name == "Sol"
    assert direct.created_at == datetime(2026, 1, 1, 1, 2, tzinfo=UTC)


def test_person_rename() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    later = datetime(2026, 1, 2, tzinfo=UTC)
    person = Person.create(uuid4(), "Ana", now=now)
    with pytest.raises(ValidationError):
        person.rename("   ", now=later)
    assert person.display_name == "Ana"
    assert person.updated_at == now
    with pytest.raises(ValidationError):
        person.rename("x" * 201, now=later)
    person.rename("  Ana María  ", now=later)
    assert person.display_name == "Ana María"
    assert person.updated_at == later
    person.rename("Ana")
    assert person.updated_at >= later


def test_person_is_living() -> None:
    tree_id = uuid4()
    as_of = date(2026, 1, 1)
    with_death = Person.create(
        tree_id,
        birth_date=FuzzyDate.parse("1900"),
        death_date=FuzzyDate.parse("1980"),
    )
    assert not with_death.is_living(as_of=as_of)

    unknown_birth = Person.create(tree_id)
    assert unknown_birth.is_living(as_of=as_of)
    unknown_year = Person.create(
        tree_id,
        birth_date=FuzzyDate(
            raw="???",
            qualifier=FuzzyDateQualifier.UNKNOWN,
            precision=FuzzyDatePrecision.UNKNOWN,
            year=None,
            month=None,
            day=None,
        ),
    )
    assert unknown_year.is_living(as_of=as_of)

    boundary_old = Person.create(tree_id, birth_date=FuzzyDate.parse("1926"))
    boundary_young = Person.create(tree_id, birth_date=FuzzyDate.parse("1927"))
    assert not boundary_old.is_living(age_years=100, as_of=as_of)
    assert boundary_young.is_living(age_years=100, as_of=as_of)
    assert boundary_old.is_living(age_years=101, as_of=as_of)
    assert not boundary_old.is_living()
    assert boundary_young.is_living()
