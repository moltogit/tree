"""HTTP contract tests for analytics endpoints (W4-M1)."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from fastapi import FastAPI

from tests.contract.conftest import (
    FakeAnalyticsService,
    FakeTreeService,
    StaticChecker,
)
from tests.contract.http_helpers import get
from tree_app.application.services.analytics_service import AnalyticsService
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain import NotFoundError
from tree_app.domain.value_objects.readiness import CheckState
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http import create_app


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
    assert body["title"] == title
    assert body["status"] == status
    if code is not None:
        assert body["code"] == code
    return body


async def test_analytics_operations_metadata_and_parameters(
    app: FastAPI, contract_doc: dict[str, Any]
) -> None:
    spec = app.openapi()
    paths = {
        ("/api/v1/trees/{tree_id}/analytics/kinship", "get"): "getKinship",
        ("/api/v1/trees/{tree_id}/analytics/timeline", "get"): "getTimeline",
        ("/api/v1/trees/{tree_id}/analytics/origins", "get"): "getOrigins",
    }
    for (path, method), operation_id in paths.items():
        operation = spec["paths"][path][method]
        assert operation["operationId"] == operation_id
        assert operation.get("tags") == ["analytics"]
        contract_path = path.removeprefix("/api/v1")
        contract_operation = contract_doc["paths"][contract_path][method]
        assert contract_operation["operationId"] == operation_id
        assert contract_operation["tags"] == ["analytics"]
        assert "200" in operation["responses"]

    kinship = spec["paths"][
        "/api/v1/trees/{tree_id}/analytics/kinship"
    ]["get"]
    params = {item["name"]: item for item in kinship["parameters"]}
    assert params["tree_id"]["required"] is True
    assert params["person_a_id"]["required"] is True
    assert params["person_b_id"]["required"] is True
    assert params["person_a_id"]["in"] == "query"
    assert params["person_b_id"]["in"] == "query"


async def test_kinship_returns_contract_shape(
    app: FastAPI, fake_analytics_service: FakeAnalyticsService
) -> None:
    tree_id = uuid4()
    person_a = uuid4()
    person_b = uuid4()
    response = await get(
        app,
        f"/api/v1/trees/{tree_id}/analytics/kinship",
        params={"person_a_id": str(person_a), "person_b_id": str(person_b)},
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "person_a_id",
        "person_b_id",
        "related",
        "relationship",
        "description",
        "degree",
        "path_person_ids",
        "path_link_ids",
    }
    assert body["person_a_id"] == str(person_a)
    assert body["person_b_id"] == str(person_b)
    assert body["related"] is True
    assert body["relationship"] == "familiar (1 paso)"
    assert body["description"] == "Ana es familiar de Beto"
    assert body["degree"] == 1
    assert body["path_person_ids"] == [str(person_a), str(person_b)]
    assert body["path_link_ids"] == ["link-1"]
    assert fake_analytics_service.calls[-1] == (
        "get_kinship",
        {
            "tree_id": tree_id,
            "person_a_id": person_a,
            "person_b_id": person_b,
        },
    )

    same = await get(
        app,
        f"/api/v1/trees/{tree_id}/analytics/kinship",
        params={"person_a_id": str(person_a), "person_b_id": str(person_a)},
    )
    assert same.status_code == 200
    assert same.json()["relationship"] == "misma persona"
    assert same.json()["degree"] is None


async def test_timeline_and_origins_return_contract_shapes(
    app: FastAPI, fake_analytics_service: FakeAnalyticsService
) -> None:
    tree_id = uuid4()
    timeline = await get(
        app, f"/api/v1/trees/{tree_id}/analytics/timeline"
    )
    assert timeline.status_code == 200
    timeline_body = timeline.json()
    assert set(timeline_body) == {"events"}
    assert len(timeline_body["events"]) == 1
    event = timeline_body["events"][0]
    assert set(event) == {
        "id",
        "person_id",
        "person_name",
        "type",
        "date_raw",
        "year",
        "place",
        "label",
    }
    assert event["type"] == "birth"
    assert event["year"] == 1900
    assert event["person_id"] == str(fake_analytics_service.person_id)
    assert fake_analytics_service.calls[-1] == (
        "get_timeline",
        {"tree_id": tree_id},
    )

    origins = await get(app, f"/api/v1/trees/{tree_id}/analytics/origins")
    assert origins.status_code == 200
    origins_body = origins.json()
    assert set(origins_body) == {"origins", "total_persons_with_place"}
    assert origins_body["total_persons_with_place"] == 1
    origin = origins_body["origins"][0]
    assert set(origin) == {"place", "count", "person_ids"}
    assert origin["place"] == "Rosario"
    assert origin["count"] == 1
    assert origin["person_ids"] == [str(fake_analytics_service.person_id)]
    assert fake_analytics_service.calls[-1] == (
        "get_origins",
        {"tree_id": tree_id},
    )


async def test_analytics_query_validation_returns_422(
    app: FastAPI, fake_analytics_service: FakeAnalyticsService
) -> None:
    tree_id = uuid4()
    valid = {"person_a_id": str(uuid4()), "person_b_id": str(uuid4())}
    path = f"/api/v1/trees/{tree_id}/analytics/kinship"

    missing_a = await get(app, path, params={"person_b_id": valid["person_b_id"]})
    missing_b = await get(app, path, params={"person_a_id": valid["person_a_id"]})
    bad_a = await get(
        app,
        path,
        params={"person_a_id": "not-a-uuid", "person_b_id": valid["person_b_id"]},
    )
    bad_b = await get(
        app,
        path,
        params={"person_a_id": valid["person_a_id"], "person_b_id": "nope"},
    )
    bad_tree = await get(
        app,
        "/api/v1/trees/not-a-uuid/analytics/kinship",
        params=valid,
    )
    for response in (missing_a, missing_b, bad_a, bad_b, bad_tree):
        assert response.status_code == 422
        assert response.headers["content-type"].startswith(
            "application/problem+json"
        )
        assert isinstance(response.json()["errors"], list)
    assert fake_analytics_service.calls == []


async def test_analytics_maps_domain_problems(
    app_factory: Any, fake_analytics_service: FakeAnalyticsService
) -> None:
    app = app_factory()
    tree_id = uuid4()
    query = {"person_a_id": str(uuid4()), "person_b_id": str(uuid4())}

    fake_analytics_service.errors["get_kinship"] = NotFoundError(
        "Tree not found"
    )
    _assert_problem(
        await get(
            app,
            f"/api/v1/trees/{tree_id}/analytics/kinship",
            params=query,
        ),
        status=404,
        title="Not Found",
        code="not_found",
    )

    fake_analytics_service.errors["get_kinship"] = NotFoundError(
        "Person not found", code="person_not_found"
    )
    _assert_problem(
        await get(
            app,
            f"/api/v1/trees/{tree_id}/analytics/kinship",
            params=query,
        ),
        status=404,
        title="Not Found",
        code="person_not_found",
    )

    fake_analytics_service.errors["get_timeline"] = NotFoundError(
        "Tree not found"
    )
    _assert_problem(
        await get(app, f"/api/v1/trees/{tree_id}/analytics/timeline"),
        status=404,
        title="Not Found",
        code="not_found",
    )

    fake_analytics_service.errors["get_origins"] = NotFoundError(
        "Tree not found"
    )
    _assert_problem(
        await get(app, f"/api/v1/trees/{tree_id}/analytics/origins"),
        status=404,
        title="Not Found",
        code="not_found",
    )


async def test_analytics_wiring_from_resources_and_injected_tree_service(
    fake_service: FakeTreeService,
) -> None:
    default_app = create_app(
        settings=Settings(_env_file=None),
        readiness_service=ReadinessService([StaticChecker("database", CheckState.OK)]),
    )
    resources = default_app.state.database_resources
    assert resources is not None
    assert default_app.state.analytics_service is resources.analytics_service
    assert isinstance(resources.analytics_service, AnalyticsService)

    fake_app = create_app(
        settings=Settings(_env_file=None, database_url=""),
        readiness_service=ReadinessService([StaticChecker("database", CheckState.OK)]),
        tree_service=fake_service,
    )
    assert fake_app.state.database_resources is None
    assert isinstance(fake_app.state.analytics_service, AnalyticsService)
    assert fake_app.state.analytics_service is not None

    custom = FakeAnalyticsService(fake_service)
    injected_app = create_app(
        settings=Settings(_env_file=None, database_url=""),
        readiness_service=ReadinessService([StaticChecker("database", CheckState.OK)]),
        tree_service=fake_service,
        analytics_service=custom,
    )
    assert injected_app.state.analytics_service is custom


async def test_analytics_without_tree_service_returns_503(fake_service: FakeTreeService) -> None:
    app = create_app(
        settings=Settings(_env_file=None, database_url=""),
        readiness_service=ReadinessService([StaticChecker("database", CheckState.OK)]),
    )
    assert app.state.analytics_service is None
    response = await get(
        app,
        f"/api/v1/trees/{uuid4()}/analytics/timeline",
    )
    _assert_problem(
        response,
        status=503,
        title="Service Unavailable",
        code="provider_unavailable",
    )
