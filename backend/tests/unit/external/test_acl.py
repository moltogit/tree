"""Unit tests for the external genealogy anti-corruption layer."""

from __future__ import annotations

import pytest

from tree_app.application.ports.external_genealogy import ExternalProviderError
from tree_app.domain.value_objects.fuzzy_date import (
    FuzzyDate,
    FuzzyDatePrecision,
    FuzzyDateQualifier,
)
from tree_app.domain.value_objects.person_values import Gender
from tree_app.infrastructure.external.acl import (
    calculate_name_similarity,
    normalize_external_date,
    normalize_external_gender,
    normalize_external_payload,
    normalize_external_place,
    normalize_external_search_results,
)


def test_normalize_payload_maps_common_fields_and_ignores_unknown() -> None:
    raw = {
        "external_id": " FS-001 ",
        "name": "  José   Pérez ",
        "gender": "M",
        "birth_date": "1898-03-12T00:00:00Z",
        "death_date": {"year": 1975, "month": 4, "day": 2},
        "birth_place": {"name": " Buenos Aires "},
        "death_place": "Rosario",
        "score": "0.75",
        "source_url": " https://example.test/FS-001 ",
        "unknown_field": {"nested": True},
    }
    candidate = normalize_external_payload("FamilySearch", raw)
    assert candidate.external_id == "FS-001"
    assert candidate.provider == "familysearch"
    assert candidate.display_name == "José Pérez"
    assert candidate.gender is Gender.MALE
    assert candidate.birth_date == FuzzyDate.parse("1898-03-12")
    assert candidate.death_date == FuzzyDate.parse("1975-04-02")
    assert candidate.birth_place == "Buenos Aires"
    assert candidate.death_place == "Rosario"
    assert candidate.score == 0.75
    assert candidate.source_url == "https://example.test/FS-001"


def test_normalize_payload_accepts_alternative_keys_and_nested_records() -> None:
    familysearch = {
        "id": "FS-9",
        "names": [
            {
                "nameForms": [
                    {"fullText": "María García"}
                ]
            }
        ],
        "sex": "F",
        "birth": {"date": "ABT 1902", "place": "Córdoba"},
        "death": {"date": {"year": 1985}, "location": {"name": "Córdoba"}},
        "genderCode": "F",
    }
    candidate = normalize_external_payload("familysearch", familysearch)
    assert candidate.display_name == "María García"
    assert candidate.gender is Gender.FEMALE
    assert candidate.birth_date == FuzzyDate.parse("ABT 1902")
    assert candidate.birth_place == "Córdoba"
    assert candidate.death_date == FuzzyDate.parse("1985")
    assert candidate.death_place == "Córdoba"

    nested = {
        "content": {
            "gedcomx": {
                "persons": [
                    {
                        "id": "FS-10",
                        "givenName": "Pedro",
                        "surname": "Sánchez",
                        "Gender": "male",
                    }
                ]
            }
        }
    }
    unwrapped = normalize_external_payload("familysearch", nested)
    assert unwrapped.external_id == "FS-10"
    assert unwrapped.display_name == "Pedro Sánchez"
    assert unwrapped.gender is Gender.MALE

    wrapped = {
        "person": {
            "person_id": 42,
            "first_name": "Ana",
            "last_name": "Martínez",
            "sexo": "mujer",
            "place": "Valencia",
        }
    }
    from_wrapped = normalize_external_payload("wikitree", wrapped)
    assert from_wrapped.external_id == "42"
    assert from_wrapped.display_name == "Ana Martínez"
    assert from_wrapped.gender is Gender.FEMALE

    names_map = {"id": "X-1", "names": {"full_name": "Rosa Gómez"}}
    assert normalize_external_payload("x", names_map).display_name == "Rosa Gómez"

    direct_map = {"id": "X-2", "name": {"full_name": "Luis Torres"}}
    assert normalize_external_payload("x", direct_map).display_name == "Luis Torres"


def test_normalize_payload_defaults_missing_name_and_unknown_provider() -> None:
    candidate = normalize_external_payload("", {"id": "X-1"})
    assert candidate.display_name == "Sin nombre"
    assert candidate.provider == "external"
    assert candidate.gender is Gender.UNKNOWN
    assert candidate.birth_date is None
    assert candidate.death_date is None
    assert candidate.birth_place is None
    assert candidate.death_place is None
    assert candidate.score == 0.0
    assert candidate.source_url is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("M", Gender.MALE),
        ("m", Gender.MALE),
        ("male", Gender.MALE),
        ("hombre", Gender.MALE),
        ("masculino", Gender.MALE),
        ("F", Gender.FEMALE),
        ("female", Gender.FEMALE),
        ("mujer", Gender.FEMALE),
        ("femenino", Gender.FEMALE),
        ("X", Gender.OTHER),
        ("other", Gender.OTHER),
        ("otro", Gender.OTHER),
        ("no binario", Gender.OTHER),
        ("unknown", Gender.UNKNOWN),
        ("desconocido", Gender.UNKNOWN),
        ("", Gender.UNKNOWN),
        (None, Gender.UNKNOWN),
        (True, Gender.UNKNOWN),
        (1, Gender.UNKNOWN),
        (3.5, Gender.UNKNOWN),
        ("weird", Gender.UNKNOWN),
        (Gender.FEMALE, Gender.FEMALE),
    ],
)
def test_normalize_external_gender(value: object, expected: Gender) -> None:
    assert normalize_external_gender(value) is expected


@pytest.mark.parametrize(
    ("value", "expected_raw", "expected_qualifier"),
    [
        ("1900", "1900", FuzzyDateQualifier.EXACT),
        ("1900-05", "1900-05", FuzzyDateQualifier.EXACT),
        ("1900-05-12", "1900-05-12", FuzzyDateQualifier.EXACT),
        ("ABT 1900", "ABT 1900", FuzzyDateQualifier.ABOUT),
        ("BEF 1950", "BEF 1950", FuzzyDateQualifier.BEFORE),
        ("AFT 1900", "AFT 1900", FuzzyDateQualifier.AFTER),
        ("BET 1900 AND 1910", "BET 1900 AND 1910", FuzzyDateQualifier.BETWEEN),
        ("1900-05-12T10:30:00", "1900-05-12", FuzzyDateQualifier.EXACT),
        ("sometime", "sometime", FuzzyDateQualifier.UNKNOWN),
        ({"year": 1900}, "1900", FuzzyDateQualifier.EXACT),
        (
            {"year": "1900", "month": "5", "day": "12"},
            "1900-05-12",
            FuzzyDateQualifier.EXACT,
        ),
        (
            {"year": 1900, "qualifier": "about"},
            "ABT 1900",
            FuzzyDateQualifier.ABOUT,
        ),
        (
            {"year": 1900, "qualifier": "before"},
            "BEF 1900",
            FuzzyDateQualifier.BEFORE,
        ),
        (
            {"year": 1900, "qualifier": "after"},
            "AFT 1900",
            FuzzyDateQualifier.AFTER,
        ),
        (
            {
                "year": 1900,
                "qualifier": "between",
                "end_year": 1910,
                "end_month": 6,
            },
            "BET 1900 AND 1910-06",
            FuzzyDateQualifier.BETWEEN,
        ),
        ({"raw": "ABT 1902"}, "ABT 1902", FuzzyDateQualifier.ABOUT),
        ({"date": {"year": 1905}}, "1905", FuzzyDateQualifier.EXACT),
        ({"date": "1905-01"}, "1905-01", FuzzyDateQualifier.EXACT),
    ],
)
def test_normalize_external_date_variants(
    value: object, expected_raw: str, expected_qualifier: FuzzyDateQualifier
) -> None:
    parsed = normalize_external_date(value)
    assert parsed is not None
    assert parsed.raw == expected_raw
    assert parsed.qualifier is expected_qualifier
    assert parsed.precision in set(FuzzyDatePrecision)


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "   ",
        {"year": None},
        {"year": 1900, "month": 13},
        {"year": 1900, "month": 5, "day": 32},
        {"year": 1900, "day": 5},
        {"year": 1900, "qualifier": "between", "end_year": 1910, "end_month": 99},
        {"year": 1900, "qualifier": "between", "end_year": 1910, "end_month": 2, "end_day": 32},
        {"raw": "", "year": 1900, "month": 13},
        {"year": True},
        123,
        object(),
    ],
)
def test_normalize_external_date_returns_none_for_malformed(value: object) -> None:
    assert normalize_external_date(value) is None


def test_normalize_external_date_between_without_end_year_falls_back() -> None:
    parsed = normalize_external_date({"year": 1900, "qualifier": "between"})
    assert parsed == FuzzyDate.parse("1900")


def test_normalize_external_date_from_fuzzy_date_instance() -> None:
    original = FuzzyDate.parse("ABT 1900")
    assert normalize_external_date(original) is original


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("  Rosario ", "Rosario"),
        ("   ", None),
        (None, None),
        ({"name": " Córdoba "}, "Córdoba"),
        ({"place": {"original": "Buenos Aires"}}, "Buenos Aires"),
        ({"city": "Santa Fe"}, "Santa Fe"),
        ({"unknown": "x"}, None),
        (123, None),
    ],
)
def test_normalize_external_place(value: object, expected: str | None) -> None:
    assert normalize_external_place(value) == expected


def test_normalize_external_date_event_place_aliases() -> None:
    raw = {
        "pid": "X-1",
        "nombre": "Ana",
        "birth": {"place": "Valencia"},
        "death": {"location": {"name": "Madrid"}},
        "fecha_nacimiento": "1910-07",
        "fecha_fallecimiento": "1999",
        "lugar_nacimiento": {"original": "Valencia"},
    }
    candidate = normalize_external_payload("sandbox", raw)
    assert candidate.birth_date == FuzzyDate.parse("1910-07")
    assert candidate.death_date == FuzzyDate.parse("1999")
    assert candidate.birth_place == "Valencia"
    assert candidate.death_place == "Madrid"


def test_normalize_payload_score_clamping_and_similarity_fallback() -> None:
    base = {"id": "X-1", "name": "José Pérez"}
    assert normalize_external_payload("p", {**base, "score": -2}).score == 0.0
    assert normalize_external_payload("p", {**base, "score": 5}).score == 1.0
    assert normalize_external_payload("p", {**base, "score": 0.42}).score == 0.42
    assert normalize_external_payload("p", {**base, "score": True}).score == 0.0
    assert (
        normalize_external_payload("p", {**base, "score": "NaN"}).score == 0.0
    )
    assert (
        normalize_external_payload(
            "p", {**base, "score": "high"}, query="José Pérez"
        ).score
        == 1.0
    )
    assert (
        normalize_external_payload("p", base, query="jose perez").score == 1.0
    )
    partial = normalize_external_payload("p", base, query="Perez")
    assert 0.0 < partial.score < 1.0


@pytest.mark.parametrize("raw", [[], "text", 42, None])
def test_normalize_payload_rejects_non_mapping(raw: object) -> None:
    with pytest.raises(ExternalProviderError) as exc_info:
        normalize_external_payload("sandbox", raw)
    assert exc_info.value.code == "malformed_external_payload"
    assert exc_info.value.status == 502


def test_normalize_payload_rejects_missing_id() -> None:
    with pytest.raises(ExternalProviderError) as exc_info:
        normalize_external_payload("sandbox", {"name": "Sin id"})
    assert exc_info.value.code == "malformed_external_payload"
    with pytest.raises(ExternalProviderError):
        normalize_external_payload("sandbox", {"id": "   "})
    with pytest.raises(ExternalProviderError):
        normalize_external_payload("sandbox", {"id": True})
    with pytest.raises(ExternalProviderError):
        normalize_external_payload("sandbox", {"profile": {"name": "no id"}})


def test_calculate_name_similarity_behaviours() -> None:
    assert calculate_name_similarity(None, "José Pérez") == 0.0
    assert calculate_name_similarity("   ", "José Pérez") == 0.0
    assert calculate_name_similarity("José", "   ") == 0.0
    assert calculate_name_similarity("Jose Perez", "josé pérez") == 1.0
    assert calculate_name_similarity("perez jose", "José Pérez") == 1.0
    assert calculate_name_similarity("Baca", "Vaca") >= 0.75
    assert calculate_name_similarity("Jose", "José Pérez") >= 0.75
    assert calculate_name_similarity("Pere", "José Pérez") > 0.4
    assert calculate_name_similarity("zzzz", "José Pérez") == 0.0
    assert calculate_name_similarity("José Pérez extra", "José Pérez") >= 0.65


def test_normalize_external_search_results_extracts_and_skips_malformed() -> None:
    payload = {
        "results": [
            {"id": "A-1", "name": "José Pérez"},
            {"name": "sin id"},
            "basura",
            {"id": "A-2", "name": "María García", "score": 0.5},
        ]
    }
    results = normalize_external_search_results(
        "sandbox", payload, query="jose perez"
    )
    assert [item.external_id for item in results] == ["A-1", "A-2"]
    assert results[0].score == 1.0
    assert results[1].score == 0.5

    limited = normalize_external_search_results("sandbox", payload, limit=1)
    assert [item.external_id for item in limited] == ["A-1"]
    assert normalize_external_search_results("sandbox", payload, limit=0) == []
    assert normalize_external_search_results("sandbox", None) == []
    assert normalize_external_search_results("sandbox", "text") == []


def test_normalize_external_search_results_handles_lists_and_nesting() -> None:
    nested_list = [
        {"matches": [{"profile": "W-1", "Name": "Ana"}]},
        {"status": 0, "matches": []},
    ]
    results = normalize_external_search_results("wikitree", nested_list)
    assert [item.external_id for item in results] == ["W-1"]

    singleton = {"id": "S-1", "name": "Solo"}
    single = normalize_external_search_results("sandbox", singleton)
    assert [item.external_id for item in single] == ["S-1"]

    gedcomx = {
        "gedcomx": {
            "persons": [
                {"id": "G-1", "name": "Uno"},
                {"id": "G-2", "name": "Dos"},
            ]
        }
    }
    mapped = normalize_external_search_results("familysearch", gedcomx)
    assert [item.external_id for item in mapped] == ["G-1", "G-2"]

    plain_list = [{"id": "L-1", "name": "Lista"}, "bad"]
    listed = normalize_external_search_results("sandbox", plain_list)
    assert [item.external_id for item in listed] == ["L-1"]
