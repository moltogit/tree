"""Integration tests for the fast full-tree subgraph JSON reader."""

from __future__ import annotations

from uuid import uuid4

from fastapi import FastAPI

from tests.contract.http_helpers import get
from tests.fakes import FakeChecker
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain import FuzzyDate, Gender, Point
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.wiring import DatabaseResources
from tree_app.infrastructure.http import create_app


async def test_fast_full_tree_subgraph_matches_service_contract(
    db: DatabaseResources, database_url: str
) -> None:
    settings = Settings(
        _env_file=None,
        env="test",
        database_url=database_url,
        database_pool_size=2,
        database_echo=False,
    )
    app: FastAPI = create_app(
        settings=settings,
        readiness_service=ReadinessService([FakeChecker("database")]),
    )
    assert app.state.subgraph_reader is not None
    service = db.tree_service
    async with app.router.lifespan_context(app):
        created = await service.create_tree(name='Familia "Test"')
        root = created.root_person
        assert root is not None
        tree_id = created.tree.id
        await service.update_person(
            root.id,
            {
                "display_name": 'Ana "La" Pérez\nÑandú',
                "gender": Gender.FEMALE,
                "birth_date": FuzzyDate.parse("BET 1940 AND 1945"),
                "death_date": FuzzyDate.parse("2020-05-01"),
                "birth_place": 'Rosario "Centro"\nÑ',
                "death_place": "Córdoba\\Sur",
                "notes": 'nota "x"\nlínea',
                "position": Point(10.5, -2.25),
            },
        )
        partner = await service.quick_create_person(
            tree_id,
            display_name="Beto",
            position=Point(1.0, 2.0),
            relative_to_person_id=root.id,
            relation_kind="partner",
        )
        child = await service.quick_create_person(
            tree_id,
            display_name="Carla",
            relative_to_person_id=root.id,
            relation_kind="child",
        )
        await service.update_person(
            child.person.id,
            {
                "birth_date": FuzzyDate.parse("1965-07-09"),
                "death_date": FuzzyDate.parse("2010"),
            },
        )
        partner_child = await service.quick_create_person(
            tree_id,
            display_name="Diego",
            relative_to_person_id=partner.person.id,
            relation_kind="child",
        )
        await service.delete_person(partner_child.person.id)

        response = await get(
            app, f"/api/v1/trees/{tree_id}/subgraph"
        )
        assert response.status_code == 200
        view = await service.get_subgraph(tree_id)
        from tree_app.infrastructure.http.converters import (
            subgraph_to_schema,
        )

        expected = subgraph_to_schema(view, settings).model_dump(
            mode="json"
        )
        assert response.json() == expected

        scoped = await get(
            app,
            f"/api/v1/trees/{tree_id}/subgraph",
            params={"root_person_id": str(root.id), "depth": 1},
        )
        scoped_view = await service.get_subgraph(
            tree_id,
            root_person_id=root.id,
            depth=1,
        )
        assert scoped.status_code == 200
        assert scoped.json() == subgraph_to_schema(
            scoped_view, settings
        ).model_dump(mode="json")

        empty_tree = await service.create_tree(
            name="Vacío", create_root_person=False
        )
        empty_response = await get(
            app, f"/api/v1/trees/{empty_tree.tree.id}/subgraph"
        )
        assert empty_response.status_code == 200
        assert empty_response.json()["persons"] == []
        assert empty_response.json()["unions"] == []
        assert empty_response.json()["links"] == []

        missing = await get(
            app, f"/api/v1/trees/{uuid4()}/subgraph"
        )
        assert missing.status_code == 404
        assert missing.headers["content-type"].startswith(
            "application/problem+json"
        )
        assert missing.json()["title"] == "Not Found"
