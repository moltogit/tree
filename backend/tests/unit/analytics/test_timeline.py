"""Unit and property tests for timeline construction."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from hypothesis import given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st

from tree_app.domain.analytics import build_timeline
from tree_app.domain.entities.person import Person
from tree_app.domain.value_objects.fuzzy_date import FuzzyDate
from tree_app.domain.value_objects.person_values import Gender

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def make_person(
    name: str,
    *,
    birth: str | None = None,
    death: str | None = None,
    birth_place: str | None = None,
    death_place: str | None = None,
    person_id: UUID | None = None,
) -> Person:
    return Person.create(
        uuid4(),
        name,
        gender=Gender.UNKNOWN,
        birth_date=FuzzyDate.parse(birth) if birth is not None else None,
        death_date=FuzzyDate.parse(death) if death is not None else None,
        birth_place=birth_place,
        death_place=death_place,
        person_id=person_id,
        now=NOW,
    )


def test_builds_birth_and_death_events_with_labels_and_places() -> None:
    ana = make_person(
        "Ana",
        birth="ABT 1920",
        death="BET 1990 AND 1995",
        birth_place="Rosario",
        death_place="Córdoba",
    )
    events = build_timeline([ana])
    assert [event.type for event in events] == ["birth", "death"]
    birth, death = events
    assert birth.id == f"birth:{ana.id}"
    assert birth.person_id == ana.id
    assert birth.person_name == "Ana"
    assert birth.date_raw == "ABT 1920"
    assert birth.year == 1920
    assert birth.place == "Rosario"
    assert birth.label == "Nacimiento de Ana"
    assert death.id == f"death:{ana.id}"
    assert death.date_raw == "BET 1990 AND 1995"
    assert death.year == 1990
    assert death.place == "Córdoba"
    assert death.label == "Fallecimiento de Ana"


def test_year_falls_back_to_end_year_and_unknown_dates_go_last() -> None:
    no_year = make_person("Sin año", birth="desconocida")
    only_start = make_person("Fin", birth="BET 1920 AND 1930")
    # Force an end_year-only fuzzy date to exercise the fallback branch.
    # Valid FuzzyDate values require a start year, so mutate a parsed one.
    forced_date = FuzzyDate.parse("BET 1920 AND 1930")
    object.__setattr__(forced_date, "year", None)
    forced = Person.create(
        uuid4(),
        "Solo fin",
        birth_date=forced_date,
        now=NOW,
    )
    events = build_timeline([no_year, only_start, forced])
    years = [event.year for event in events]
    assert years == [1920, 1930, None]
    assert events[-1].person_name == "Sin año"
    assert events[-1].year is None


def test_ordering_ties_birth_before_death_then_name_and_id() -> None:
    person_id = uuid4()
    same_year = make_person("Zoe", birth="1900", death="1900", person_id=person_id)
    alba = make_person("Alba", birth="1900")
    # Insert in reverse order to ensure sorting is not input-order dependent.
    events = build_timeline([same_year, alba])
    assert [(event.person_name, event.type) for event in events] == [
        ("Alba", "birth"),
        ("Zoe", "birth"),
        ("Zoe", "death"),
    ]

    tied_ids = [uuid4(), uuid4()]
    tied = [
        make_person("Igual", birth="1900", person_id=person_id_)
        for person_id_ in tied_ids
    ]
    ordered = build_timeline(tied)
    assert [event.id for event in ordered] == sorted(
        f"birth:{pid}" for pid in tied_ids
    )


def test_person_without_dates_produces_no_events() -> None:
    assert build_timeline([make_person("Ana")]) == []


@given(
    births=st.lists(
        st.one_of(
            st.none(),
            st.tuples(
                st.sampled_from([1900, 1950, 2000]),
                st.sampled_from(["1900", "ABT 1900", "BET 1950 AND 1960"]),
            ),
        ),
        max_size=12,
    )
)
@hypothesis_settings(max_examples=30, deadline=None)
def test_timeline_is_canonically_ordered(
    births: list[tuple[int, str] | None],
) -> None:
    persons = [
        make_person(f"P{index}", birth=None if item is None else item[1])
        for index, item in enumerate(births)
    ]
    events = build_timeline(persons)
    assert len(events) == sum(1 for item in births if item is not None)
    seen_unknown = False
    known_years: list[int] = []
    for event in events:
        if event.year is None:
            seen_unknown = True
        else:
            assert not seen_unknown
            known_years.append(event.year)
    assert known_years == sorted(known_years)
    # Rebuilding from reversed input is identical.
    assert build_timeline(list(reversed(persons))) == events
