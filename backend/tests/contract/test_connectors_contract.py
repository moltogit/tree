"""HTTP contract tests for the external genealogy connector (W4-M2)."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from fastapi import FastAPI

from tests.contract.conftest import (
    FakeExternalService,
    FakeTreeService,
    StaticChecker,
)
from tests.contract.http_helpers import get
from tree_app.application.ports.external_genealogy import ExternalProviderError
from tree_app.application.services.external_genealogy_service import (
    ExternalGenealogyService,
)
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain import NotFoundError
from tree_app.domain.value_objects.readiness import CheckState
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http import create_app
from tree_app.infrastructure.http.schemas import (
    ExternalPersonRecord,
    ExternalSearchResponse,
)


def _assert_problem(
    response: Any,
    *,
    status: int,
    title: str,
    code: str | None = None,
) -> dict[str, Any]:
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["type"] == "about:blank"
    assert body["title"] == title
    assert body["status"] == status
    if code is not None:
        assert body["code"] == code
    return body


async def test_connector_operation_metadata_and_parameters(
    app: FastAPI, contract_doc: dict[str, Any]
) -> None:
    spec = app.openapi()
    path = "/api/v1/trees/{tree_id}/connectors/external/search"
    operation = spec["paths"][path]["get"]
    assert operation["operationId"] == "searchExternalConnector"
    assert operation.get("tags") == ["connectors"]
    contract_operation = contract_doc["paths"][
        "/trees/{tree_id}/connectors/external/search"
    ]["get"]
    assert contract_operation["operationId"] == "searchExternalConnector"
    assert contract_operation["tags"] == ["connectors"]
    assert "200" in operation["responses"]

    params = {item["name"]: item for item in operation["parameters"]}
    assert params["tree_id"]["required"] is True
    assert params["query"]["required"] is True
    assert params["query"]["in"] == "query"
    assert params["query"]["schema"]["minLength"] == 1
    assert params["query"]["schema"]["maxLength"] == 200
    assert params["provider"]["required"] is False
    assert params["provider"]["schema"]["default"] == "sandbox"


async def test_external_search_returns_contract_shape(
    app: FastAPI,
    fake_external_service: FakeExternalService,
) -> None:
    tree_id = uuid4()
    response = await get(
        app,
        f"/api/v1/trees/{tree_id}/connectors/external/search",
        params={"query": "  José Pérez  "},
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"provider", "query", "results", "warnings"}
    assert body["provider"] == "sandbox"
    assert body["query"] == "José Pérez"
    assert body["warnings"] == []
    assert len(body["results"]) == 1
    record = body["results"][0]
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
    assert record["external_id"] == "sandbox-001"
    assert record["provider"] == "sandbox"
    assert record["display_name"] == "José Pérez"
    assert record["gender"] == "male"
    assert record["birth_date"]["raw"] == "1898-03-12"
    assert record["death_date"]["raw"] == "ABT 1975"
    assert record["birth_place"] == "Buenos Aires"
    assert record["death_place"] == "Rosario"
    assert record["score"] == 0.98
    assert record["source_url"] == (
        "https://sandbox.example/tree/person/sandbox-001"
    )
    assert fake_external_service.calls[-1] == (
        "search",
        {
            "tree_id": tree_id,
            "query": "  José Pérez  ",
            "provider": "sandbox",
            "limit": 10,
        },
    )


async def test_external_search_validation_errors(
    app: FastAPI, fake_external_service: FakeExternalService
) -> None:
    tree_id = uuid4()
    path = f"/api/v1/trees/{tree_id}/connectors/external/search"

    missing = await get(app, path)
    empty = await get(app, path, params={"query": ""})
    too_long = await get(app, path, params={"query": "x" * 201})
    whitespace = await get(app, path, params={"query": "   "})
    bad_tree = await get(
        app,
        "/api/v1/trees/not-a-uuid/connectors/external/search",
        params={"query": "Ana"},
    )
    for response in (missing, empty, too_long):
        assert response.status_code == 422
        assert response.headers["content-type"].startswith(
            "application/problem+json"
        )
        assert isinstance(response.json()["errors"], list)
    assert whitespace.status_code == 422
    assert whitespace.json()["code"] == "validation_error"
    assert bad_tree.status_code == 422


async def test_external_search_unknown_provider_returns_422(
    app: FastAPI,
) -> None:
    response = await get(
        app,
        f"/api/v1/trees/{uuid4()}/connectors/external/search",
        params={"query": "Ana", "provider": "unknown"},
    )
    _assert_problem(
        response,
        status=422,
        title="Unprocessable Entity",
        code="unsupported_provider",
    )


async def test_external_search_maps_tree_not_found_and_provider_errors(
    app_factory: Any, fake_external_service: FakeExternalService
) -> None:
    app = app_factory()
    tree_id = uuid4()

    fake_external_service.errors["search"] = NotFoundError(
        "Tree not found", code="not_found"
    )
    missing_tree = await get(
        app,
        f"/api/v1/trees/{tree_id}/connectors/external/search",
        params={"query": "Ana"},
    )
    _assert_problem(
        missing_tree, status=404, title="Not Found", code="not_found"
    )

    fake_external_service.errors["search"] = ExternalProviderError(
        "Provider failed"
    )
    provider_down = await get(
        app,
        f"/api/v1/trees/{tree_id}/connectors/external/search",
        params={"query": "Ana"},
    )
    body = _assert_problem(
        provider_down,
        status=503,
        title="Service Unavailable",
        code="external_provider_unavailable",
    )
    assert body["detail"] == "Provider failed"
    assert body["instance"] == (
        f"/api/v1/trees/{tree_id}/connectors/external/search"
    )


async def test_external_search_handler_ignores_wrong_exception_type() -> None:
    from starlette.requests import Request

    from tree_app.infrastructure.http import errors as http_errors

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/x",
        "headers": [],
        "query_string": b"",
        "server": ("testserver", 80),
        "scheme": "http",
    }
    response = await http_errors.external_provider_error_handler(
        Request(scope), RuntimeError("x")
    )
    assert response.status_code == 500


async def test_external_search_wiring_and_missing_service(
    fake_service: FakeTreeService,
) -> None:
    default_app = create_app(
        settings=Settings(_env_file=None),
        readiness_service=ReadinessService(
            [StaticChecker("database", CheckState.OK)]
        ),
    )
    resources = default_app.state.database_resources
    assert resources is not None
    assert default_app.state.external_service is resources.external_service
    assert isinstance(
        resources.external_service, ExternalGenealogyService
    )
    assert isinstance(default_app.state.external_service, ExternalGenealogyService)
    assert default_app.state.external_service is not None

    fake_app = create_app(
        settings=Settings(_env_file=None, database_url=""),
        readiness_service=ReadinessService(
            [StaticChecker("database", CheckState.OK)]
        ),
        tree_service=fake_service,
    )
    assert fake_app.state.database_resources is None
    assert isinstance(fake_app.state.external_service, ExternalGenealogyService)
    assert fake_app.state.external_service is not None

    custom = FakeExternalService(fake_service)
    injected_app = create_app(
        settings=Settings(_env_file=None, database_url=""),
        readiness_service=ReadinessService(
            [StaticChecker("database", CheckState.OK)]
        ),
        tree_service=fake_service,
        external_service=custom,  # type: ignore[arg-type]
    )
    assert injected_app.state.external_service is custom

    no_tree_app = create_app(
        settings=Settings(_env_file=None, database_url=""),
        readiness_service=ReadinessService(
            [StaticChecker("database", CheckState.OK)]
        ),
    )
    assert no_tree_app.state.external_service is None
    response = await get(
        no_tree_app,
        f"/api/v1/trees/{uuid4()}/connectors/external/search",
        params={"query": "Ana"},
    )
    _assert_problem(
        response,
        status=503,
        title="Service Unavailable",
        code="provider_unavailable",
    )


def test_external_http_schema_round_trip() -> None:
    schema = ExternalSearchResponse(
        provider="sandbox",
        query="Ana",
        results=[
            ExternalPersonRecord(
                external_id="sandbox-1",
                provider="sandbox",
                display_name="Ana",
                gender="female",
                birth_date=None,
                death_date=None,
                birth_place=None,
                death_place=None,
                score=0.5,
                source_url=None,
            )
        ],
        warnings=["aviso"],
    )
    assert schema.results[0].external_id == "sandbox-1"
    assert schema.warnings == ["aviso"]
