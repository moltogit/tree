"""HTTP contract tests for the snapshot endpoints (W2-M2)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI

from tests.contract.conftest import FakeSnapshotService, FakeTreeService
from tests.contract.http_helpers import get, post
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain import NotFoundError, ValidationError
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.snapshots.service import SnapshotService
from tree_app.infrastructure.http import create_app

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def _assert_problem(
    response: Any,
    *,
    status: int,
    title: str,
    code: str,
) -> dict[str, Any]:
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["title"] == title
    assert body["status"] == status
    assert body["code"] == code
    return body


async def test_snapshot_operation_ids_paths_tags_and_status_codes(
    app: FastAPI, contract_doc: dict[str, Any]
) -> None:
    spec = app.openapi()
    expected = {
        ("/api/v1/trees/{tree_id}/snapshots", "get"): "listSnapshots",
        ("/api/v1/trees/{tree_id}/snapshots", "post"): "createSnapshot",
        (
            "/api/v1/trees/{tree_id}/snapshots/{snapshot_id}/restore",
            "post",
        ): "restoreSnapshot",
    }
    for (path, method), operation_id in expected.items():
        operation = spec["paths"][path][method]
        assert operation["operationId"] == operation_id
        assert operation.get("tags") == ["snapshots"]
        contract_path = path.removeprefix("/api/v1")
        assert contract_doc["paths"][contract_path][method][
            "operationId"
        ] == operation_id
    assert spec["paths"]["/api/v1/trees/{tree_id}/snapshots"]["post"][
        "responses"
    ].get("201")
    assert spec["paths"][
        "/api/v1/trees/{tree_id}/snapshots/{snapshot_id}/restore"
    ]["post"]["responses"].get("200")


async def test_create_snapshot_with_and_without_body_and_list(
    app: FastAPI,
    fake_snapshot_service: FakeSnapshotService,
) -> None:
    tree_id = (await post(app, "/api/v1/trees", json={"name": "Familia"})).json()[
        "tree"
    ]["id"]

    no_body = await post(app, f"/api/v1/trees/{tree_id}/snapshots")
    assert no_body.status_code == 201
    created = no_body.json()
    assert set(created) == {
        "id",
        "tree_id",
        "label",
        "reason",
        "created_at",
        "person_count",
        "union_count",
    }
    assert created["tree_id"] == tree_id
    assert created["label"] is None
    assert created["reason"] is None
    assert created["person_count"] == 1
    assert created["union_count"] == 0
    method, kwargs = fake_snapshot_service.calls[-1]
    assert method == "create_snapshot"
    assert kwargs == {
        "tree_id": UUID(tree_id),
        "label": None,
        "reason": None,
    }

    empty_body = await post(app, f"/api/v1/trees/{tree_id}/snapshots", json={})
    assert empty_body.status_code == 201
    assert empty_body.json()["label"] is None

    explicit = await post(
        app,
        f"/api/v1/trees/{tree_id}/snapshots",
        json={"label": "Manual", "reason": "before-edit"},
    )
    assert explicit.status_code == 201
    explicit_snapshot = explicit.json()
    assert explicit_snapshot["label"] == "Manual"
    assert explicit_snapshot["reason"] == "before-edit"

    listed = await get(app, f"/api/v1/trees/{tree_id}/snapshots")
    assert listed.status_code == 200
    body = listed.json()
    assert set(body) == {"snapshots"}
    ids = [item["id"] for item in body["snapshots"]]
    assert explicit_snapshot["id"] in ids
    assert created["id"] in ids
    assert len(ids) == 3


async def test_restore_snapshot_response_and_automatic_backup(
    app: FastAPI,
    fake_snapshot_service: FakeSnapshotService,
) -> None:
    tree_id = (await post(app, "/api/v1/trees", json={})).json()["tree"]["id"]
    tree_uuid = UUID(tree_id)
    snapshot = fake_snapshot_service.seed_snapshot(
        tree_uuid,
        snapshot_id=uuid4(),
        label="Base",
        created_at=NOW,
    )

    restored = await post(
        app,
        f"/api/v1/trees/{tree_id}/snapshots/{snapshot.id}/restore",
    )
    assert restored.status_code == 200
    body = restored.json()
    assert set(body) == {"snapshot_id", "restored_at", "backup_snapshot_id"}
    assert body["snapshot_id"] == str(snapshot.id)
    assert body["backup_snapshot_id"] is not None
    assert datetime.fromisoformat(body["restored_at"]) <= datetime.now(UTC)

    listed = await get(app, f"/api/v1/trees/{tree_id}/snapshots")
    backup = next(
        item
        for item in listed.json()["snapshots"]
        if item["id"] == body["backup_snapshot_id"]
    )
    assert backup["reason"] == "pre_restore"
    assert backup["label"] == "Antes de restaurar"

    # Listing orders newest first.
    older = fake_snapshot_service.seed_snapshot(
        tree_uuid, created_at=NOW - timedelta(days=1)
    )
    listed_again = await get(app, f"/api/v1/trees/{tree_id}/snapshots")
    ordered = [item["id"] for item in listed_again.json()["snapshots"]]
    assert ordered.index(backup["id"]) < ordered.index(str(older.id))


async def test_snapshot_request_validation_returns_422(app: FastAPI) -> None:
    tree_id = (await post(app, "/api/v1/trees", json={})).json()["tree"]["id"]
    extra = await post(
        app,
        f"/api/v1/trees/{tree_id}/snapshots",
        json={"extra": 1},
    )
    assert extra.status_code == 422
    assert extra.headers["content-type"].startswith(
        "application/problem+json"
    )
    long_label = await post(
        app,
        f"/api/v1/trees/{tree_id}/snapshots",
        json={"label": "x" * 201},
    )
    assert long_label.status_code == 422
    long_reason = await post(
        app,
        f"/api/v1/trees/{tree_id}/snapshots",
        json={"reason": "x" * 201},
    )
    assert long_reason.status_code == 422
    bad_snapshot_id = await post(
        app,
        f"/api/v1/trees/{tree_id}/snapshots/not-a-uuid/restore",
    )
    assert bad_snapshot_id.status_code == 422


async def test_snapshot_errors_map_to_problem_details_with_codes(
    app_factory: Any,
    fake_snapshot_service: FakeSnapshotService,
) -> None:
    app = app_factory()
    tree_id = (await post(app, "/api/v1/trees", json={})).json()["tree"]["id"]

    missing_snapshot = await post(
        app, f"/api/v1/trees/{tree_id}/snapshots/{uuid4()}/restore"
    )
    assert missing_snapshot.status_code == 200  # fake auto-seeds for schemathesis

    fake_snapshot_service.errors["restore_snapshot"] = NotFoundError(
        "Snapshot not found", code="snapshot_not_found"
    )
    not_found = await post(
        app, f"/api/v1/trees/{tree_id}/snapshots/{uuid4()}/restore"
    )
    _assert_problem(
        not_found,
        status=404,
        title="Not Found",
        code="snapshot_not_found",
    )

    fake_snapshot_service.errors.clear()
    fake_snapshot_service.errors["list_snapshots"] = NotFoundError("Tree not found")
    missing_tree = await get(app, f"/api/v1/trees/{tree_id}/snapshots")
    _assert_problem(
        missing_tree,
        status=404,
        title="Not Found",
        code="not_found",
    )

    fake_snapshot_service.errors.clear()
    fake_snapshot_service.errors["create_snapshot"] = ValidationError(
        "Snapshot label must be at most 200 characters"
    )
    invalid = await post(app, f"/api/v1/trees/{tree_id}/snapshots", json={})
    _assert_problem(
        invalid,
        status=422,
        title="Unprocessable Entity",
        code="validation_error",
    )


def test_wiring_snapshot_service_from_resources_and_injected_service(
    fake_service: FakeTreeService,
    fake_snapshot_service: FakeSnapshotService,
) -> None:
    default_app = create_app(
        settings=Settings(_env_file=None),
        readiness_service=ReadinessService([]),
    )
    assert isinstance(default_app.state.snapshot_service, SnapshotService)
    assert (
        default_app.state.snapshot_service
        is default_app.state.database_resources.snapshot_service
    )

    injected_app = create_app(
        settings=Settings(_env_file=None),
        readiness_service=ReadinessService([]),
        tree_service=fake_service,
        snapshot_service=fake_snapshot_service,
    )
    assert injected_app.state.snapshot_service is fake_snapshot_service
    assert injected_app.state.database_resources is None
