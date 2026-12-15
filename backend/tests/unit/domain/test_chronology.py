import calendar
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tree_app.domain import (
    ChronologicalCoherenceSpecification,
    ChronologicalInconsistencyError,
    FuzzyDate,
    FuzzyDatePrecision,
    Person,
)


def _person(
    birth: FuzzyDate | None = None, death: FuzzyDate | None = None
) -> Person:
    return Person.create(
        uuid4(),
        birth_date=birth,
        death_date=death,
        now=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_person_chronology_handles_missing_or_unknown() -> None:
    assert ChronologicalCoherenceSpecification.is_satisfied_by_person(
        _person(birth=FuzzyDate.parse("1900"))
    )
    assert ChronologicalCoherenceSpecification.is_satisfied_by_person(
        _person(death=FuzzyDate.parse("1950"))
    )
    assert ChronologicalCoherenceSpecification.is_satisfied_by_person(
        _person(birth=FuzzyDate.parse("unknown"), death=FuzzyDate.parse("1950"))
    )


def test_person_chronology_year_and_finer_comparisons() -> None:
    valid = _person(FuzzyDate.parse("1900"), FuzzyDate.parse("1950"))
    same_year = _person(FuzzyDate.parse("1900"), FuzzyDate.parse("1900"))
    invalid_year = _person(FuzzyDate.parse("1950"), FuzzyDate.parse("1949"))
    fine_invalid = _person(FuzzyDate.parse("1900-05"), FuzzyDate.parse("1900-04"))
    fine_valid = _person(FuzzyDate.parse("1900-05"), FuzzyDate.parse("1900-06"))
    day_invalid = _person(
        FuzzyDate.parse("1900-05-12"), FuzzyDate.parse("1900-05-11")
    )
    day_valid = _person(FuzzyDate.parse("1900-05-12"), FuzzyDate.parse("1900-05-12"))
    coarse_ok = _person(FuzzyDate.parse("1900"), FuzzyDate.parse("1900-01-01"))

    assert ChronologicalCoherenceSpecification.is_satisfied_by_person(valid)
    assert ChronologicalCoherenceSpecification.is_satisfied_by_person(same_year)
    assert ChronologicalCoherenceSpecification.is_satisfied_by_person(fine_valid)
    assert ChronologicalCoherenceSpecification.is_satisfied_by_person(day_valid)
    assert ChronologicalCoherenceSpecification.is_satisfied_by_person(coarse_ok)
    assert not ChronologicalCoherenceSpecification.is_satisfied_by_person(invalid_year)
    assert not ChronologicalCoherenceSpecification.is_satisfied_by_person(fine_invalid)
    assert not ChronologicalCoherenceSpecification.is_satisfied_by_person(day_invalid)

    ChronologicalCoherenceSpecification.ensure_valid_person(valid)
    with pytest.raises(ChronologicalInconsistencyError) as error:
        ChronologicalCoherenceSpecification.ensure_valid_person(fine_invalid)
    assert error.value.code == "chronological_inconsistency"


def test_filiation_requires_minimum_parent_age() -> None:
    parent_ok = _person(FuzzyDate.parse("1900"))
    child_ok = _person(FuzzyDate.parse("1910"))
    parent_too_young = _person(FuzzyDate.parse("1901"))
    parent_after_child = _person(FuzzyDate.parse("1920"))
    unknown_parent = _person(FuzzyDate.parse("unknown"))
    unknown_child = _person()

    ChronologicalCoherenceSpecification.ensure_valid_filiation(parent_ok, child_ok)
    ChronologicalCoherenceSpecification.ensure_valid_filiation(
        parent_ok, child_ok, min_parent_age_years=10
    )
    ChronologicalCoherenceSpecification.ensure_valid_filiation(unknown_parent, child_ok)
    ChronologicalCoherenceSpecification.ensure_valid_filiation(parent_ok, unknown_child)
    ChronologicalCoherenceSpecification.ensure_valid_filiation(parent_ok, child_ok, 0)
    with pytest.raises(ChronologicalInconsistencyError):
        ChronologicalCoherenceSpecification.ensure_valid_filiation(
            parent_too_young, child_ok
        )
    with pytest.raises(ChronologicalInconsistencyError):
        ChronologicalCoherenceSpecification.ensure_valid_filiation(
            parent_after_child, child_ok
        )
    with pytest.raises(ChronologicalInconsistencyError):
        ChronologicalCoherenceSpecification.ensure_valid_filiation(
            parent_ok, child_ok, min_parent_age_years=11
        )


@st.composite
def _fuzzy_date_for_year(draw: st.DrawFn, year: int) -> FuzzyDate:
    month = draw(st.one_of(st.none(), st.integers(min_value=1, max_value=12)))
    if month is None:
        day = None
    else:
        max_day = calendar.monthrange(year, month)[1]
        day = draw(
            st.one_of(st.none(), st.integers(min_value=1, max_value=max_day))
        )
    raw = f"{year:04d}"
    if month is not None:
        raw += f"-{month:02d}"
    if day is not None:
        raw += f"-{day:02d}"
    return FuzzyDate.parse(raw)


@st.composite
def _birth_and_death(draw: st.DrawFn) -> tuple[FuzzyDate, FuzzyDate]:
    birth_year = draw(st.integers(min_value=1900, max_value=2100))
    death_year = birth_year + draw(st.integers(min_value=-2, max_value=2))
    birth = draw(_fuzzy_date_for_year(birth_year))
    death = draw(_fuzzy_date_for_year(death_year))
    return birth, death


def _expected_coherent(birth: FuzzyDate, death: FuzzyDate) -> bool:
    if birth.year is None or death.year is None:
        return True
    if death.year != birth.year:
        return death.year > birth.year
    finer = {FuzzyDatePrecision.MONTH, FuzzyDatePrecision.DAY}
    if birth.precision in finer and death.precision in finer:
        assert birth.month is not None
        assert death.month is not None
        if death.month != birth.month:
            return death.month > birth.month
        if (
            birth.precision is FuzzyDatePrecision.DAY
            and death.precision is FuzzyDatePrecision.DAY
        ):
            assert birth.day is not None
            assert death.day is not None
            return death.day >= birth.day
    return True


@given(dates=_birth_and_death())
@settings(max_examples=50, deadline=None)
def test_person_chronology_property(dates: tuple[FuzzyDate, FuzzyDate]) -> None:
    birth, death = dates
    person = _person(birth, death)
    expected = _expected_coherent(birth, death)
    assert ChronologicalCoherenceSpecification.is_satisfied_by_person(person) is expected
    if expected:
        ChronologicalCoherenceSpecification.ensure_valid_person(person)
    else:
        with pytest.raises(ChronologicalInconsistencyError):
            ChronologicalCoherenceSpecification.ensure_valid_person(person)


@st.composite
def _living_scenario(draw: st.DrawFn) -> tuple[int | None, int, int, bool]:
    birth_year = draw(st.one_of(st.none(), st.integers(min_value=1850, max_value=2025)))
    as_of_year = draw(st.integers(min_value=1900, max_value=2100))
    age_years = draw(st.integers(min_value=0, max_value=130))
    has_death = draw(st.booleans())
    return birth_year, as_of_year, age_years, has_death


@given(data=_living_scenario())
@settings(max_examples=50, deadline=None)
def test_is_living_definition_and_monotonicity(
    data: tuple[int | None, int, int, bool],
) -> None:
    birth_year, as_of_year, age_years, has_death = data
    birth = FuzzyDate.parse(str(birth_year)) if birth_year is not None else None
    death = FuzzyDate.parse(str(as_of_year + 1)) if has_death else None
    person = Person.create(
        uuid4(),
        birth_date=birth,
        death_date=death,
        now=datetime(2026, 1, 1, tzinfo=UTC),
    )
    as_of = date(as_of_year, 1, 1)

    if has_death:
        assert not person.is_living(age_years=age_years, as_of=as_of)
    elif birth_year is None:
        assert person.is_living(age_years=age_years, as_of=as_of)
    else:
        assert person.is_living(age_years=age_years, as_of=as_of) is (
            birth_year > as_of_year - age_years
        )

    assert person.is_living(
        age_years=age_years + 5, as_of=as_of
    ) >= person.is_living(age_years=age_years, as_of=as_of)
    assert person.is_living(
        age_years=age_years, as_of=date(as_of_year + 5, 1, 1)
    ) <= person.is_living(age_years=age_years, as_of=as_of)


@given(
    parent_year=st.integers(min_value=1800, max_value=2100),
    age_gap=st.integers(min_value=-5, max_value=30),
    min_age=st.integers(min_value=0, max_value=25),
)
@settings(max_examples=50, deadline=None)
def test_filiation_property(
    parent_year: int, age_gap: int, min_age: int
) -> None:
    child_year = parent_year + age_gap
    parent = _person(FuzzyDate.parse(str(parent_year)))
    child = _person(FuzzyDate.parse(str(child_year)))
    expected_valid = parent_year <= child_year - min_age
    if expected_valid:
        ChronologicalCoherenceSpecification.ensure_valid_filiation(
            parent, child, min_parent_age_years=min_age
        )
    else:
        with pytest.raises(ChronologicalInconsistencyError):
            ChronologicalCoherenceSpecification.ensure_valid_filiation(
                parent, child, min_parent_age_years=min_age
            )
