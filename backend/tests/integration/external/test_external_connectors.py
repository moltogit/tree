"""Real PostgreSQL integration tests for the external connector endpoint."""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi import FastAPI

from tests.contract.http_helpers import get
from tests.fakes import FakeChecker
from tree_app.application.dto import ExternalPersonCandidate
from tree_app.application.ports.external_genealogy import ExternalProviderError
from tree_app.application.services.external_genealogy_service import (
    ExternalGenealogyService,
)
from tree_app.application.services.graph_service import TreeService
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain.value_objects.readiness import CheckState
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.wiring import DatabaseResources
from tree_app.infrastructure.http import create_app


class _FailingProvider:
    provider_name = "broken"

    async def search(
        self, query: str, *, limit: int = 10
    ) -> list[ExternalPersonCandidate]:
        raise ExternalProviderError("Provider unavailable")

    async def get_person(
        self, external_id: str
    ) -> ExternalPersonCandidate | None:
        return None


@pytest.fixture
def external_app(db: DatabaseResources, database_url: str) -> FastAPI:
    settings = Settings(
        env="test",
        database_url=database_url,
        database_pool_size=2,
        database_echo=False,
    )
    return create_app(
        settings=settings,
        readiness_service=ReadinessService(
            [FakeChecker("database", CheckState.OK)]
        ),
        tree_service=db.tree_service,
    )


async def _create_tree(service: TreeService) -> str:
    result = await service.create_tree(
        name="Conector Externo", create_root_person=True
    )
    return str(result.tree.id)


async def test_external_search_sandbox_real_tree(
    external_app: FastAPI, db: DatabaseResources
) -> None:
    assert isinstance(
        external_app.state.external_service, ExternalGenealogyService
    )
    tree_id = await _create_tree(db.tree_service)

    response = await get(
        external_app,
        f"/api/v1/trees/{tree_id}/connectors/external/search",
        params={"query": "perez"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"provider", "query", "results", "warnings"}
    assert body["provider"] == "sandbox"
    assert body["query"] == "perez"
    assert body["warnings"] == []
    assert body["results"]
    first = body["results"][0]
    assert first["external_id"] == "sandbox-001"
    assert first["provider"] == "sandbox"
    assert first["display_name"] == "José Pérez"
    assert first["gender"] == "male"
    assert first["birth_date"]["raw"] == "1898-03-12"
    assert first["death_date"]["raw"] == "1975"
    assert first["birth_place"] == "Buenos Aires"
    assert first["death_place"] == "Rosario"
    assert 0.0 <= first["score"] <= 1.0
    assert first["source_url"] == (
        "https://sandbox.example/tree/person/sandbox-001"
    )

    ordering = [
        (-record["score"], record["external_id"])
        for record in body["results"]
    ]
    assert ordering == sorted(ordering)
    for record in body["results"]:
        assert set(record) == {
            "external_id",
            "provider",
            "display_name",
            "gender",
            "birth_date",
            "death_date",
            "birth_place",
            "death_place",
            "score",
            "source_url",
        }
        assert 0.0 <= record["score"] <= 1.0

    accented = await get(
        external_app,
        f"/api/v1/trees/{tree_id}/connectors/external/search",
        params={"query": "PÉREZ", "provider": "sandbox"},
    )
    assert accented.status_code == 200
    assert accented.json()["provider"] == "sandbox"
    assert accented.json()["results"][0]["external_id"] == "sandbox-001"

    no_match = await get(
        external_app,
        f"/api/v1/trees/{tree_id}/connectors/external/search",
        params={"query": "zzzzzz"},
    )
    assert no_match.status_code == 200
    assert no_match.json()["results"] == []
    assert no_match.json()["warnings"] == []


async def test_external_search_validation_and_missing_tree(
    external_app: FastAPI, db: DatabaseResources
) -> None:
    tree_id = await _create_tree(db.tree_service)
    path = f"/api/v1/trees/{tree_id}/connectors/external/search"

    missing_query = await get(external_app, path)
    empty_query = await get(external_app, path, params={"query": ""})
    long_query = await get(external_app, path, params={"query": "x" * 201})
    whitespace_query = await get(
        external_app, path, params={"query": "   "}
    )
    bad_tree = await get(
        external_app,
        "/api/v1/trees/not-a-uuid/connectors/external/search",
        params={"query": "Ana"},
    )
    for response in (missing_query, empty_query, long_query, bad_tree):
        assert response.status_code == 422
        assert response.headers["content-type"].startswith(
            "application/problem+json"
        )
        assert isinstance(response.json()["errors"], list)
    assert whitespace_query.status_code == 422
    assert whitespace_query.headers["content-type"].startswith(
        "application/problem+json"
    )
    assert whitespace_query.json()["code"] == "validation_error"

    unknown_provider = await get(
        external_app,
        path,
        params={"query": "Ana", "provider": "unknown"},
    )
    assert unknown_provider.status_code == 422
    assert unknown_provider.headers["content-type"].startswith(
        "application/problem+json"
    )
    assert unknown_provider.json()["code"] == "unsupported_provider"

    missing_tree = await get(
        external_app,
        f"/api/v1/trees/{uuid4()}/connectors/external/search",
        params={"query": "Ana"},
    )
    assert missing_tree.status_code == 404
    assert missing_tree.headers["content-type"].startswith(
        "application/problem+json"
    )
    assert missing_tree.json()["code"] == "not_found"


async def test_external_search_provider_failure_returns_503_not_500(
    db: DatabaseResources, database_url: str
) -> None:
    tree_id = await _create_tree(db.tree_service)
    settings = Settings(
        env="test",
        database_url=database_url,
        database_pool_size=2,
        database_echo=False,
    )
    app = create_app(
        settings=settings,
        readiness_service=ReadinessService(
            [FakeChecker("database", CheckState.OK)]
        ),
        tree_service=db.tree_service,
        external_service=ExternalGenealogyService(
            db.tree_service, {"broken": _FailingProvider()}
        ),
    )
    response = await get(
        app,
        f"/api/v1/trees/{tree_id}/connectors/external/search",
        params={"query": "Ana", "provider": "broken"},
    )
    assert response.status_code == 503
    assert response.status_code != 500
    assert response.headers["content-type"].startswith(
        "application/problem+json"
    )
    body = response.json()
    assert body["title"] == "Service Unavailable"
    assert body["code"] == "external_provider_unavailable"
    assert body["detail"] == "Provider unavailable"
    assert body["instance"] == (
        f"/api/v1/trees/{tree_id}/connectors/external/search"
    )
