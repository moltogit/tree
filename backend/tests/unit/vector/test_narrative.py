"""Unit tests for the person-context narrative builder."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from tree_app.application.dto import SubgraphView
from tree_app.domain.entities.person import Person
from tree_app.domain.entities.tree import Tree
from tree_app.domain.entities.union import Union
from tree_app.domain.sources import SourceCitation
from tree_app.domain.value_objects.fuzzy_date import FuzzyDate
from tree_app.domain.value_objects.person_values import Gender
from tree_app.infrastructure.vector.narrative import build_person_context

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def test_person_context_includes_profile_relatives_notes_and_sources() -> None:
    tree = Tree(id=uuid4(), name="Familia", created_at=NOW, updated_at=NOW)
    ana = Person.create(
        tree.id,
        "Ana García",
        gender=Gender.FEMALE,
        birth_date=FuzzyDate.parse("ABT 1940"),
        death_date=FuzzyDate.parse("2010"),
        birth_place="Rosario",
        death_place="Córdoba",
        notes="Nota extensa sobre su vida en el campo.",
        now=NOW,
    )
    beto = Person.create(
        tree.id,
        "Beto García",
        gender=Gender.MALE,
        birth_date=FuzzyDate.parse("1942-03-04"),
        now=NOW,
    )
    carla = Person.create(
        tree.id,
        "Carla Niña",
        gender=Gender.FEMALE,
        birth_date=FuzzyDate.parse("1970"),
        now=NOW,
    )
    madre = Person.create(
        tree.id,
        "Elena Madre",
        gender=Gender.FEMALE,
        birth_date=FuzzyDate.parse("1915"),
        now=NOW,
    )
    union_parents = Union.create(
        tree.id, partners=[madre.id], children=[ana.id], now=NOW
    )
    union_partner = Union.create(
        tree.id, partners=[ana.id, beto.id], children=[carla.id], now=NOW
    )
    view = SubgraphView(
        tree=tree,
        persons=[ana, beto, carla, madre],
        unions=[union_parents, union_partner],
        links=[],
    )
    source = SourceCitation.create(
        tree.id,
        person_id=ana.id,
        title="Acta de nacimiento",
        url="https://example.com/acta",
        citation_text="Registro civil de Rosario",
        now=NOW,
    )

    text, metadata = build_person_context(view, ana, [source])

    assert "Nombre: Ana García" in text
    assert "Género: femenino" in text
    assert "Fecha de nacimiento: ABT 1940" in text
    assert "Fecha de fallecimiento: 2010" in text
    assert "Lugar de nacimiento: Rosario" in text
    assert "Lugar de fallecimiento: Córdoba" in text
    assert "Notas: Nota extensa sobre su vida en el campo." in text
    assert "Padres: Elena Madre (1915)" in text
    assert "Parejas: Beto García (1942)" in text
    assert "Hijos/as: Carla Niña (1970)" in text
    assert "Acta de nacimiento (https://example.com/acta)" in text
    assert "Registro civil de Rosario" in text
    assert metadata["person_id"] == str(ana.id)
    assert metadata["tree_id"] == str(tree.id)
    assert metadata["name"] == "Ana García"
    assert metadata["gender"] == "female"
    assert metadata["birth_year"] == 1940
    assert metadata["death_year"] == 2010
    assert metadata["birth_place"] == "Rosario"
    assert metadata["death_place"] == "Córdoba"


def test_person_context_without_relatives_or_optional_fields_is_stable() -> None:
    tree = Tree(id=uuid4(), name="Familia", created_at=NOW, updated_at=NOW)
    solo = Person.create(tree.id, "Solo", now=NOW)
    view = SubgraphView(tree=tree, persons=[solo], unions=[], links=[])

    first, metadata = build_person_context(view, solo)
    second, _ = build_person_context(view, solo)

    assert first == second
    assert "Nombre: Solo" in first
    assert "Género: desconocido" in first
    assert "Sin vínculos familiares registrados." in first
    assert "Fuentes:" not in first
    assert "birth_year" not in metadata
    assert "death_year" not in metadata
    assert metadata["gender"] == "unknown"


def test_relative_with_death_year_only_formats_dagger_year() -> None:
    tree = Tree(id=uuid4(), name="Familia", created_at=NOW, updated_at=NOW)
    child = Person.create(tree.id, "Hijo", now=NOW)
    parent = Person.create(
        tree.id,
        "Padre",
        death_date=FuzzyDate.parse("1999"),
        now=NOW,
    )
    union = Union.create(
        tree.id, partners=[parent.id], children=[child.id], now=NOW
    )
    view = SubgraphView(
        tree=tree, persons=[parent, child], unions=[union], links=[]
    )
    text, _ = build_person_context(view, child)
    assert "Padres: Padre (†1999)" in text
