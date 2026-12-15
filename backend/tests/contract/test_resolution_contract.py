"""HTTP contract tests for semantic resolution endpoints (W3-M3)."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI

from tests.contract.conftest import (
    FakeResolutionService,
    FakeTreeService,
    StaticChecker,
)
from tests.contract.http_helpers import get, post
from tree_app.application.resolution.service import ResolutionService
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain import ConflictError, NotFoundError, ValidationError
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


async def test_resolution_operations_metadata_and_parameters(
    app: FastAPI, contract_doc: dict[str, Any]
) -> None:
    spec = app.openapi()
    candidates = spec["paths"]["/api/v1/trees/{tree_id}/resolution/candidates"]["get"]
    assert candidates["operationId"] == "listResolutionCandidates"
    assert candidates.get("tags") == ["resolution"]
    threshold = next(p for p in candidates["parameters"] if p["name"] == "threshold")
    assert threshold["schema"]["minimum"] == 0
    assert threshold["schema"]["maximum"] == 1
    assert threshold["schema"]["default"] == 0.75
    limit = next(p for p in candidates["parameters"] if p["name"] == "limit")
    assert limit["schema"]["minimum"] == 1
    assert limit["schema"]["maximum"] == 100
    assert limit["schema"]["default"] == 20

    merge = spec["paths"]["/api/v1/trees/{tree_id}/resolution/merge"]["post"]
    assert merge["operationId"] == "mergePersons"
    assert merge.get("tags") == ["resolution"]

    contract_candidates = contract_doc["paths"][
        "/trees/{tree_id}/resolution/candidates"
    ]["get"]
    contract_merge = contract_doc["paths"][
        "/trees/{tree_id}/resolution/merge"
    ]["post"]
    assert contract_candidates["operationId"] == "listResolutionCandidates"
    assert contract_merge["operationId"] == "mergePersons"


async def test_list_candidates_returns_contract_shape(
    app: FastAPI, fake_resolution_service: FakeResolutionService
) -> None:
    tree_id = uuid4()
    response = await get(
        app,
        f"/api/v1/trees/{tree_id}/resolution/candidates",
        params={"threshold": 0.8, "limit": 5},
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"candidates"}
    assert len(body["candidates"]) == 1
    candidate = body["candidates"][0]
    assert set(candidate) == {
        "id",
        "score",
        "reasons",
        "confidence",
        "person_a",
        "person_b",
    }
    assert candidate["confidence"] == "high"
    assert candidate["reasons"] == ["name_similarity", "same_birth_date"]
    assert candidate["person_a"]["tree_id"] == str(tree_id)
    assert fake_resolution_service.calls[-1] == (
        "list_candidates",
        {"tree_id": tree_id, "threshold": 0.8, "limit": 5},
    )


async def test_list_candidates_query_validation(
    app: FastAPI, fake_resolution_service: FakeResolutionService
) -> None:
    tree_id = uuid4()
    for params in (
        {"threshold": -0.1},
        {"threshold": 1.1},
        {"limit": 0},
        {"limit": 101},
        {"threshold": "abc"},
        {"limit": "abc"},
    ):
        response = await get(
            app,
            f"/api/v1/trees/{tree_id}/resolution/candidates",
            params=params,
        )
        assert response.status_code == 422
        assert response.headers["content-type"].startswith(
            "application/problem+json"
        )
        assert isinstance(response.json()["errors"], list)

    bad_tree = await get(
        app, "/api/v1/trees/not-a-uuid/resolution/candidates"
    )
    assert bad_tree.status_code == 422
    assert fake_resolution_service.calls == []


async def test_merge_persons_returns_contract_shape_with_dry_run(
    app: FastAPI, fake_resolution_service: FakeResolutionService
) -> None:
    tree_id = uuid4()
    primary_id = uuid4()
    secondary_id = uuid4()
    response = await post(
        app,
        f"/api/v1/trees/{tree_id}/resolution/merge",
        json={
            "primary_person_id": str(primary_id),
            "secondary_person_id": str(secondary_id),
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "primary_person",
        "secondary_person_id",
        "snapshot_id",
        "undo_token",
        "moved_links",
        "dry_run",
    }
    assert body["dry_run"] is False
    assert body["primary_person"]["id"] == str(primary_id)
    assert body["secondary_person_id"] == str(secondary_id)
    assert body["moved_links"] == 1
    assert UUID(body["snapshot_id"])
    assert body["undo_token"]
    assert fake_resolution_service.calls[-1] == (
        "merge_persons",
        {
            "tree_id": tree_id,
            "primary_person_id": primary_id,
            "secondary_person_id": secondary_id,
            "dry_run": False,
        },
    )

    dry = await post(
        app,
        f"/api/v1/trees/{tree_id}/resolution/merge",
        json={
            "primary_person_id": str(primary_id),
            "secondary_person_id": str(secondary_id),
            "dry_run": True,
        },
    )
    assert dry.status_code == 200
    dry_body = dry.json()
    assert dry_body["dry_run"] is True
    assert dry_body["snapshot_id"] is None
    assert dry_body["undo_token"] is None


async def test_merge_persons_request_validation(
    app: FastAPI, fake_resolution_service: FakeResolutionService
) -> None:
    tree_id = uuid4()
    payload = {
        "primary_person_id": str(uuid4()),
        "secondary_person_id": str(uuid4()),
    }
    missing = await post(
        app, f"/api/v1/trees/{tree_id}/resolution/merge", json={}
    )
    assert missing.status_code == 422
    assert missing.headers["content-type"].startswith("application/problem+json")
    extra = await post(
        app,
        f"/api/v1/trees/{tree_id}/resolution/merge",
        json={**payload, "unexpected": True},
    )
    assert extra.status_code == 422
    bad_uuid = await post(
        app,
        f"/api/v1/trees/{tree_id}/resolution/merge",
        json={"primary_person_id": "bad", "secondary_person_id": payload["secondary_person_id"]},
    )
    assert bad_uuid.status_code == 422
    bad_tree = await post(
        app,
        "/api/v1/trees/not-a-uuid/resolution/merge",
        json=payload,
    )
    assert bad_tree.status_code == 422
    assert fake_resolution_service.calls == []


async def test_merge_persons_maps_domain_problems(
    app_factory: Any, fake_resolution_service: FakeResolutionService
) -> None:
    app = app_factory()
    tree_id = uuid4()
    payload = {
        "primary_person_id": str(uuid4()),
        "secondary_person_id": str(uuid4()),
    }
    path = f"/api/v1/trees/{tree_id}/resolution/merge"

    fake_resolution_service.errors["merge_persons"] = ValidationError(
        "Cannot merge a person with themselves", code="same_person"
    )
    _assert_problem(
        await post(app, path, json=payload),
        status=422,
        title="Unprocessable Entity",
        code="same_person",
    )

    fake_resolution_service.errors["merge_persons"] = ConflictError(
        "Merge would create an ancestry cycle", code="merge_cycle"
    )
    _assert_problem(
        await post(app, path, json=payload),
        status=409,
        title="Conflict",
        code="merge_cycle",
    )

    fake_resolution_service.errors["merge_persons"] = NotFoundError(
        "Secondary person not found", code="person_not_found"
    )
    _assert_problem(
        await post(app, path, json=payload),
        status=404,
        title="Not Found",
        code="person_not_found",
    )


async def test_resolution_missing_tree_returns_problem(
    app_factory: Any, fake_resolution_service: FakeResolutionService
) -> None:
    app = app_factory()
    fake_resolution_service.errors["list_candidates"] = NotFoundError(
        "Tree not found"
    )
    response = await get(
        app, f"/api/v1/trees/{uuid4()}/resolution/candidates"
    )
    _assert_problem(
        response, status=404, title="Not Found", code="not_found"
    )


async def test_resolution_without_configured_service_returns_503(
    fake_service: FakeTreeService,
) -> None:
    app = create_app(
        settings=Settings(_env_file=None, database_url=""),
        readiness_service=ReadinessService([StaticChecker("database", CheckState.OK)]),
        tree_service=fake_service,
    )
    assert app.state.resolution_service is None
    response = await get(
        app, f"/api/v1/trees/{uuid4()}/resolution/candidates"
    )
    _assert_problem(
        response,
        status=503,
        title="Service Unavailable",
        code="provider_unavailable",
    )


async def test_resolution_wiring_uses_resources() -> None:
    app = create_app(
        settings=Settings(_env_file=None),
        readiness_service=ReadinessService([StaticChecker("database", CheckState.OK)]),
    )
    resources = app.state.database_resources
    assert resources is not None
    assert app.state.resolution_service is resources.resolution_service
    assert isinstance(resources.resolution_service, ResolutionService)
