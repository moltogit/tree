"""Unit tests for the tolerant GEDCOM parser."""

from __future__ import annotations

from pathlib import Path

import pytest

from tree_app.domain.errors import ValidationError
from tree_app.domain.value_objects.fuzzy_date import (
    FuzzyDatePrecision,
    FuzzyDateQualifier,
)
from tree_app.domain.value_objects.person_values import Gender
from tree_app.infrastructure.gedcom.parser import (
    MAX_GEDCOM_BYTES,
    MAX_GEDCOM_LINES,
    parse_gedcom,
)

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "gedcom"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_familia_55_three_generations_and_fuzzy_dates() -> None:
    document = parse_gedcom(_read("familia_55.ged"))

    assert document.version == "5.5.1"
    assert len(document.persons) == 8
    assert len(document.families) == 3
    assert document.warnings == []

    by_xref = {person.xref: person for person in document.persons}
    juan = by_xref["@I1@"]
    assert juan.display_name == "Juan Pérez"
    assert juan.gender is Gender.MALE
    assert juan.birth_date is not None
    assert juan.birth_date.raw == "1930-03-10"
    assert juan.birth_date.qualifier is FuzzyDateQualifier.EXACT
    assert juan.birth_date.precision is FuzzyDatePrecision.DAY
    assert (juan.birth_date.year, juan.birth_date.month, juan.birth_date.day) == (
        1930,
        3,
        10,
    )
    assert juan.birth_place == "Rosario, Santa Fe"
    assert juan.death_date is not None
    assert juan.death_date.raw == "AFT 2000"
    assert juan.death_date.qualifier is FuzzyDateQualifier.AFTER
    assert juan.death_place == "Córdoba"
    assert juan.notes == "Fundador de la familia"

    maria = by_xref["@I2@"]
    assert maria.display_name == "María Gómez"
    assert maria.gender is Gender.FEMALE
    assert maria.birth_date is not None
    assert maria.birth_date.raw == "ABT 1932"
    assert maria.birth_date.qualifier is FuzzyDateQualifier.ABOUT
    assert maria.birth_date.precision is FuzzyDatePrecision.YEAR

    carlos = by_xref["@I3@"]
    assert carlos.birth_date is not None
    assert carlos.birth_date.raw == "BET 1955 AND 1956"
    assert carlos.birth_date.qualifier is FuzzyDateQualifier.BETWEEN
    assert carlos.birth_date.year == 1955
    assert carlos.birth_date.end_year == 1956

    ana = by_xref["@I5@"]
    assert ana.birth_date is not None
    assert ana.birth_date.raw == "BEF 1960"
    assert ana.birth_date.qualifier is FuzzyDateQualifier.BEFORE
    assert ana.notes == "Segunda esposa de Carlos"

    families = {family.xref: family for family in document.families}
    assert families["@F1@"].partner_xrefs == ["@I1@", "@I2@"]
    assert families["@F1@"].child_xrefs == ["@I3@", "@I4@"]
    assert families["@F2@"].partner_xrefs == ["@I3@", "@I5@"]
    assert families["@F2@"].child_xrefs == ["@I7@"]
    assert families["@F3@"].partner_xrefs == ["@I6@", "@I4@"]
    assert families["@F3@"].child_xrefs == ["@I8@"]


def test_parse_familia_70_reads_header_version() -> None:
    document = parse_gedcom(_read("familia_70.ged"))

    assert document.version == "7.0"
    assert len(document.persons) == 3
    assert len(document.families) == 1
    assert document.warnings == []
    assert document.families[0].partner_xrefs == ["@I2@", "@I1@"]


def test_parse_special_names_sex_u_multiline_notes_and_unknown_dates() -> None:
    document = parse_gedcom(_read("especiales.ged"))

    assert len(document.persons) == 3
    assert len(document.families) == 1
    assert document.warnings == []
    by_xref = {person.xref: person for person in document.persons}

    nicolas = by_xref["@I1@"]
    assert nicolas.display_name == "Nicolás Muñoz"
    assert nicolas.notes == "Primera línea\nSegunda líneay concatenada"
    assert nicolas.birth_place == "Bogotá"

    sofia = by_xref["@I2@"]
    assert sofia.display_name == "Sofía Peña"
    assert sofia.gender is Gender.UNKNOWN
    assert sofia.birth_date is not None
    assert sofia.birth_date.raw == "12 MAY 1900"
    assert sofia.birth_date.qualifier is FuzzyDateQualifier.UNKNOWN
    assert sofia.birth_date.precision is FuzzyDatePrecision.UNKNOWN
    assert sofia.birth_place == "Medellín"

    unnamed = by_xref["@I3@"]
    assert unnamed.display_name == "Sin nombre"
    assert unnamed.gender is Gender.UNKNOWN
    assert unnamed.birth_date is not None
    assert unnamed.birth_date.raw == "BET 1900 AND 1800"
    assert unnamed.birth_date.qualifier is FuzzyDateQualifier.UNKNOWN


def test_parse_malformed_collects_warnings_and_filters_dangling_refs() -> None:
    document = parse_gedcom(_read("malformado.ged"))

    assert len(document.persons) == 2
    assert [person.display_name for person in document.persons] == [
        "Pedro Sano",
        "Rosa Sana",
    ]
    families = {family.xref: family for family in document.families}
    assert set(families) == {"@F1@", "@F2@"}
    assert families["@F1@"].partner_xrefs == ["@I1@"]
    assert families["@F1@"].child_xrefs == ["@I2@"]
    assert families["@F2@"].partner_xrefs == ["@I1@", "@I2@"]
    assert families["@F2@"].child_xrefs == []
    assert any("malformada" in warning for warning in document.warnings)
    assert any("nivel" in warning for warning in document.warnings)
    assert any("duplicado" in warning for warning in document.warnings)
    assert any("@I999@" in warning for warning in document.warnings)
    assert any("@I404@" in warning for warning in document.warnings)
    assert any("pareja e hijo/a" in warning for warning in document.warnings)


def test_parse_invalid_without_individuals_raises_empty_gedcom() -> None:
    with pytest.raises(ValidationError) as exc_info:
        parse_gedcom(_read("invalido.ged"))
    assert exc_info.value.code == "empty_gedcom"


def test_parse_garbage_raises_invalid_gedcom() -> None:
    with pytest.raises(ValidationError) as exc_info:
        parse_gedcom("esto no es gedcom\n tampoco esto\n")
    assert exc_info.value.code == "invalid_gedcom"


def test_parse_limits_and_empty_payload() -> None:
    with pytest.raises(ValidationError) as too_big:
        parse_gedcom("x" * (MAX_GEDCOM_BYTES + 1))
    assert too_big.value.code == "invalid_gedcom"

    with pytest.raises(ValidationError) as too_many_lines:
        parse_gedcom("0 HEAD\n" * (MAX_GEDCOM_LINES + 1))
    assert too_many_lines.value.code == "invalid_gedcom"

    with pytest.raises(ValidationError) as empty:
        parse_gedcom("")
    assert empty.value.code == "invalid_gedcom"


def test_parse_tolerates_bom_crlf_level_gaps_and_unknown_tags() -> None:
    text = (
        "\ufeff0 HEAD\r\n"
        "1 GEDC\r\n"
        "2 VERS 5.5.1\r\n"
        "0 @I1@ INDI\r\n"
        "2 DATE 1800\r\n"
        "1 NAME Ana /López/\r\n"
        "1 SEX F\r\n"
        "1 OCCU Doctora\r\n"
        "1 NOTE Nota\r\n"
        "2 CONT ampliada\r\n"
        "1 NOTE Otra nota\r\n"
        "0 @F1@ FAM\r\n"
        "1 WIFE @I1@\r\n"
        "0 TRLR\r\n"
    )
    document = parse_gedcom(text)
    assert document.version == "5.5.1"
    assert len(document.persons) == 1
    person = document.persons[0]
    assert person.display_name == "Ana López"
    assert person.gender is Gender.FEMALE
    assert person.birth_date is None
    assert person.notes == "Nota\nampliada\nOtra nota"
    assert any("nivel" in warning for warning in document.warnings)
    assert document.families[0].partner_xrefs == ["@I1@"]


def test_parse_bad_event_date_and_invalid_xref_warn() -> None:
    text = (
        "0 HEAD\n"
        "0 @I1@ INDI\n"
        "1 NAME A\n"
        "1 BIRT\n"
        "2 DATE " + "1" * 130 + "\n"
        "0 @F1@ FAM\n"
        "1 HUSB not-an-xref\n"
        "1 CHIL @I1@\n"
        "5 0 TRLR\n"
    )
    document = parse_gedcom(text)
    assert document.persons[0].birth_date is None
    assert document.families[0].partner_xrefs == []
    assert document.families[0].child_xrefs == ["@I1@"]
    assert any("fecha" in warning for warning in document.warnings)
    assert any("referencia" in warning for warning in document.warnings)
