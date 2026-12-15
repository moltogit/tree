"""Unit tests for the deterministic offline sandbox provider."""

from __future__ import annotations

from tree_app.domain.value_objects.person_values import Gender
from tree_app.infrastructure.external.sandbox import SandboxExternalProvider


async def test_sandbox_search_is_deterministic_and_sorted() -> None:
    provider = SandboxExternalProvider()
    first = await provider.search("Jose")
    second = await provider.search("Jose")
    assert first == second
    assert first
    assert all(item.provider == "sandbox" for item in first)
    assert all(0.0 <= item.score <= 1.0 for item in first)
    assert [(-item.score, item.external_id) for item in first] == sorted(
        (-item.score, item.external_id) for item in first
    )
    assert all(
        item.source_url == f"https://sandbox.example/tree/person/{item.external_id}"
        for item in first
    )


async def test_sandbox_search_normalizes_accents_and_case() -> None:
    provider = SandboxExternalProvider()
    accented = await provider.search("JOSÉ PÉREZ")
    plain = await provider.search("jose perez")
    assert [item.external_id for item in accented] == ["sandbox-001"]
    assert [item.external_id for item in plain] == ["sandbox-001"]
    assert accented[0].score == 1.0
    assert accented[0].display_name == "José Pérez"
    assert accented[0].gender is Gender.MALE
    assert accented[0].birth_date is not None
    assert accented[0].birth_date.raw == "1898-03-12"
    assert accented[0].death_date is not None
    assert accented[0].death_date.raw == "1975"

    maria = await provider.search("maria garcia")
    assert maria[0].external_id == "sandbox-002"
    assert maria[0].gender is Gender.FEMALE
    assert maria[0].birth_date is not None
    assert maria[0].birth_date.raw == "ABT 1902"


async def test_sandbox_search_filters_no_match_and_empty_query() -> None:
    provider = SandboxExternalProvider()
    assert await provider.search("") == []
    assert await provider.search("   ") == []
    assert await provider.search("\t\n") == []
    assert await provider.search("zzzzzz") == []
    assert await provider.search("Ana", limit=0) == []
    assert await provider.search("Ana", limit=-1) == []


async def test_sandbox_search_respects_limit_and_returns_fuzzy_dates() -> None:
    provider = SandboxExternalProvider()
    all_matches = await provider.search("a", limit=100)
    assert len(all_matches) > 2
    limited = await provider.search("a", limit=2)
    assert len(limited) == 2
    assert limited == all_matches[:2]

    gomez = await provider.search("gomez")
    assert gomez
    rosa = next(item for item in gomez if item.external_id == "sandbox-008")
    assert rosa.birth_date is not None
    assert rosa.birth_date.raw == "1920-05"
    assert rosa.death_date is None
    assert rosa.death_place is None


async def test_sandbox_search_phonetic_and_unknown_gender() -> None:
    provider = SandboxExternalProvider()
    sanchez = await provider.search("sanches")
    assert sanchez[0].external_id == "sandbox-005"
    assert sanchez[0].gender is Gender.MALE

    carmen = await provider.search("carmen diaz")
    assert carmen[0].external_id == "sandbox-009"
    assert carmen[0].gender is Gender.UNKNOWN


async def test_sandbox_get_person_and_custom_records() -> None:
    provider = SandboxExternalProvider()
    found = await provider.get_person("sandbox-002")
    assert found is not None
    assert found.external_id == "sandbox-002"
    assert found.display_name == "María García"
    assert found.score == 1.0
    assert await provider.get_person("missing") is None
    assert await provider.get_person("") is None
    assert await provider.get_person("   ") is None
    assert await provider.get_person(123) is None  # type: ignore[arg-type]

    custom = SandboxExternalProvider(
        records=[
            {
                "external_id": "custom-1",
                "display_name": "Ana Custom",
                "gender": "X",
                "birth_date": "2000",
            }
        ]
    )
    results = await custom.search("ana")
    assert len(results) == 1
    assert results[0].external_id == "custom-1"
    assert results[0].gender is Gender.OTHER
    assert await custom.search("zzz") == []
