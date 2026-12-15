"""Unit tests for name normalization and Spanish phonetic keys."""

from __future__ import annotations

import pytest

from tree_app.domain.resolution.normalization import (
    is_placeholder_name,
    normalize_name,
    normalize_text_for_embedding,
    phonetic_key,
    tokenize_name,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  José   PÉREZ,  ", "jose perez"),
        ("María-José O'Connor", "maria jose o connor"),
        ("  ", ""),
        ("GONZÁLEZ", "gonzalez"),
        ("Núñez (hijo)", "nunez hijo"),
    ],
)
def test_normalize_name(raw: str, expected: str) -> None:
    assert normalize_name(raw) == expected


def test_normalize_text_for_embedding_matches_name_normalization() -> None:
    assert normalize_text_for_embedding("Pérez, José") == "perez jose"
    assert tokenize_name("Pérez, José") == ["perez", "jose"]
    assert tokenize_name("   ") == []


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Pérez", "Perez"),
        ("Pérez", "Peres"),
        ("Baca", "Vaca"),
        ("Casa", "Kasa"),
        ("Zapata", "Sapata"),
        ("Giménez", "Jimenez"),
        ("Llano", "Yano"),
        ("Hernández", "Ernandez"),
        ("Bbbaca", "Baca"),
    ],
)
def test_phonetic_key_collapses_equivalent_spanish_sounds(
    left: str, right: str
) -> None:
    assert phonetic_key(left) == phonetic_key(right)


def test_phonetic_key_is_deterministic_and_documented_shape() -> None:
    assert phonetic_key("Pérez") == "peres"
    assert phonetic_key("Llano") == "yano"
    assert phonetic_key("Baca") == "baka"
    assert phonetic_key("") == ""
    assert phonetic_key("  123 ") == ""
    with pytest.raises(TypeError):
        phonetic_key(1)  # type: ignore[arg-type]


def test_placeholders() -> None:
    assert is_placeholder_name("Sin nombre")
    assert is_placeholder_name("  SIN NOMBRE ")
    assert is_placeholder_name("Desconocido")
    assert not is_placeholder_name("Ana")
    with pytest.raises(TypeError):
        normalize_name(None)  # type: ignore[arg-type]
