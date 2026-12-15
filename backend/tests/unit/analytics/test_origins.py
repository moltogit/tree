"""Unit and property tests for origins aggregation."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from hypothesis import given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st

from tree_app.domain.analytics import aggregate_origins
from tree_app.domain.analytics.origins import _normalize_place_key
from tree_app.domain.entities.person import Person
from tree_app.domain.value_objects.person_values import Gender

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def make_person(
    name: str,
    *,
    birth_place: str | None = None,
    person_id: UUID | None = None,
) -> Person:
    return Person.create(
        uuid4(),
        name,
        gender=Gender.UNKNOWN,
        birth_place=birth_place,
        person_id=person_id,
        now=NOW,
    )


def test_groups_accents_case_and_whitespace_preserving_first_display() -> None:
    first = make_person("Ana", birth_place="  Córdoba  ")
    second = make_person("Beto", birth_place="cordoba")
    third = make_person("Carla", birth_place="CÓRDOBA   ")
    other = make_person("Dario", birth_place="Buenos Aires")
    no_place = make_person("Eva", birth_place=None)
    empty_place = make_person("Fede", birth_place="   ")

    result = aggregate_origins(
        [first, second, third, other, no_place, empty_place]
    )
    assert result.total_persons_with_place == 4
    assert [origin.place for origin in result.origins] == [
        "Córdoba",
        "Buenos Aires",
    ]
    cordoba = result.origins[0]
    assert cordoba.count == 3
    assert cordoba.person_ids == sorted(
        [first.id, second.id, third.id], key=str
    )
    buenos_aires = result.origins[1]
    assert buenos_aires.count == 1
    assert buenos_aires.person_ids == [other.id]


def test_ordering_by_count_desc_then_place_and_dedup_persons() -> None:
    a = make_person("A", birth_place="Zeta")
    b = make_person("B", birth_place="Alfa")
    c = make_person("C", birth_place="Alfa")
    d = make_person("D", birth_place="Beta")
    result = aggregate_origins([a, b, c, d, a])
    assert [(item.place, item.count) for item in result.origins] == [
        ("Alfa", 2),
        ("Beta", 1),
        ("Zeta", 1),
    ]
    assert result.total_persons_with_place == 4


def test_empty_place_set() -> None:
    result = aggregate_origins([make_person("Ana")])
    assert result.origins == []
    assert result.total_persons_with_place == 0


def test_normalize_place_key() -> None:
    assert _normalize_place_key("  Córdoba   del   Valle ") == "cordoba del valle"
    assert _normalize_place_key("CÓRDOBA") == _normalize_place_key("cordoba")


PLACE_OPTIONS = [
    "Córdoba",
    "cordoba",
    "  CÓRDOBA ",
    "Buenos Aires",
    "buenos   aires",
    "Rosario",
    "San José",
    "san jose",
    None,
    "   ",
]


@given(
    places=st.lists(st.sampled_from(PLACE_OPTIONS), max_size=15),
)
@hypothesis_settings(max_examples=40, deadline=None)
def test_origins_invariants(
    places: list[str | None],
) -> None:
    persons = [
        make_person(f"P{index}", birth_place=place)
        for index, place in enumerate(places)
    ]
    result = aggregate_origins(persons)
    expected_total = sum(
        1
        for place in places
        if place is not None and place.strip()
    )
    assert result.total_persons_with_place == expected_total
    assert sum(origin.count for origin in result.origins) == expected_total

    normalized_keys: list[str] = []
    all_person_ids: set[UUID] = set()
    for origin in result.origins:
        assert origin.count >= 1
        assert origin.count == len(origin.person_ids)
        assert len(set(origin.person_ids)) == origin.count
        assert origin.person_ids == sorted(origin.person_ids, key=str)
        assert not all_person_ids.intersection(origin.person_ids)
        all_person_ids.update(origin.person_ids)
        normalized_keys.append(_normalize_place_key(origin.place))
    assert len(set(normalized_keys)) == len(normalized_keys)
    counts = [origin.count for origin in result.origins]
    assert counts == sorted(counts, reverse=True)
