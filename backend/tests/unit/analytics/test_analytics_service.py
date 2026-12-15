"""Unit tests for the application AnalyticsService with an in-memory tree."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from tests.contract.conftest import FakeTreeService

from tree_app.application.services.analytics_service import AnalyticsService
from tree_app.domain import FuzzyDate, Gender, NotFoundError, Person, Union

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


async def _seeded_service() -> tuple[AnalyticsService, FakeTreeService, dict[str, object]]:
    fake = FakeTreeService()
    created = await fake.create_tree(name="Familia", create_root_person=False)
    tree_id = created.tree.id
    mother = Person(
        id=uuid4(),
        tree_id=tree_id,
        display_name="Ana",
        gender=Gender.FEMALE,
        birth_date=FuzzyDate.parse("ABT 1940"),
        birth_place="Córdoba",
        created_at=NOW,
        updated_at=NOW,
    )
    child = Person(
        id=uuid4(),
        tree_id=tree_id,
        display_name="Beto",
        gender=Gender.MALE,
        birth_date=FuzzyDate.parse("1965"),
        death_date=FuzzyDate.parse("2020"),
        birth_place="cordoba",
        death_place="Rosario",
        created_at=NOW,
        updated_at=NOW,
    )
    loner = Person(
        id=uuid4(),
        tree_id=tree_id,
        display_name="Solo",
        gender=Gender.UNKNOWN,
        birth_place=None,
        created_at=NOW,
        updated_at=NOW,
    )
    for person in (mother, child, loner):
        fake.persons[person.id] = person
    union = Union.create(
        tree_id,
        partners=[mother.id],
        children=[child.id],
        now=NOW,
    )
    fake.unions[union.id] = union
    return AnalyticsService(fake), fake, {
        "tree_id": tree_id,
        "mother": mother,
        "child": child,
        "loner": loner,
    }


async def test_get_kinship_timeline_and_origins() -> None:
    service, _, data = await _seeded_service()
    tree_id = data["tree_id"]
    mother = data["mother"]
    child = data["child"]
    assert isinstance(tree_id, object)
    assert isinstance(mother, Person)
    assert isinstance(child, Person)

    kinship = await service.get_kinship(tree_id, mother.id, child.id)  # type: ignore[arg-type]
    assert kinship.related is True
    assert kinship.relationship == "hijo"
    assert kinship.degree == 1
    assert kinship.description == "Ana es madre de Beto"

    timeline = await service.get_timeline(tree_id)  # type: ignore[arg-type]
    assert [event.type for event in timeline] == ["birth", "birth", "death"]
    assert timeline[0].id == f"birth:{mother.id}"
    assert timeline[1].year == 1965
    assert timeline[-1].year == 2020

    origins = await service.get_origins(tree_id)  # type: ignore[arg-type]
    assert origins.total_persons_with_place == 2
    assert origins.origins[0].place == "Córdoba"
    assert origins.origins[0].count == 2


async def test_missing_person_and_tree_errors() -> None:
    service, fake, data = await _seeded_service()
    tree_id = data["tree_id"]
    mother = data["mother"]
    assert isinstance(mother, Person)
    missing = uuid4()
    with pytest.raises(NotFoundError) as exc_a:
        await service.get_kinship(tree_id, missing, mother.id)  # type: ignore[arg-type]
    assert exc_a.value.code == "person_not_found"
    with pytest.raises(NotFoundError) as exc_b:
        await service.get_kinship(tree_id, mother.id, missing)  # type: ignore[arg-type]
    assert exc_b.value.code == "person_not_found"

    fake.errors["get_tree"] = NotFoundError("Tree not found")
    with pytest.raises(NotFoundError) as exc_tree:
        await service.get_timeline(tree_id)  # type: ignore[arg-type]
    assert exc_tree.value.code == "not_found"
