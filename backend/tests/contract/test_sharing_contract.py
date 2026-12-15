"""HTTP contract tests for the sharing endpoints (W2-M1)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI

from tests.contract.conftest import FakeShareService, FakeTreeService
from tests.contract.http_helpers import delete, get, patch, post
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain import (
    NotFoundError,
    ShareExpiredError,
    ShareLink,
    ShareRevokedError,
    ShareRole,
    ValidationError,
)
from tree_app.infrastructure.auth.service import ShareService
from tree_app.infrastructure.config import Settings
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


async def test_sharing_operation_ids_paths_tags_and_status_codes(
    app: FastAPI, contract_doc: dict[str, Any]
) -> None:
    spec = app.openapi()
    expected = {
        ("/api/v1/trees/{tree_id}/shares", "get"): "listShareLinks",
        ("/api/v1/trees/{tree_id}/shares", "post"): "createShareLink",
        (
            "/api/v1/trees/{tree_id}/shares/{share_id}",
            "delete",
        ): "revokeShareLink",
        ("/api/v1/share/{token}", "get"): "getSharedTree",
        (
            "/api/v1/share/{token}/persons/quick",
            "post",
        ): "quickCreateSharedPerson",
        (
            "/api/v1/share/{token}/persons/{person_id}",
            "patch",
        ): "updateSharedPerson",
        (
            "/api/v1/share/{token}/persons/{person_id}",
            "delete",
        ): "deleteSharedPerson",
        ("/api/v1/share/{token}/links", "post"): "createSharedLink",
        (
            "/api/v1/share/{token}/links/{link_id}",
            "delete",
        ): "deleteSharedLink",
        (
            "/api/v1/share/{token}/undo/{undo_token}",
            "post",
        ): "undoSharedOperation",
    }
    for (path, method), operation_id in expected.items():
        operation = spec["paths"][path][method]
        assert operation["operationId"] == operation_id
        assert operation.get("tags") == ["sharing"]
        # Every expected path/method exists in the frozen contract too.
        contract_path = path.removeprefix("/api/v1")
        assert contract_doc["paths"][contract_path][method][
            "operationId"
        ] == operation_id
    assert spec["paths"]["/api/v1/trees/{tree_id}/shares"]["post"][
        "responses"
    ].get("201")
    assert spec["paths"]["/api/v1/share/{token}/links"]["post"][
        "responses"
    ].get("201")


async def test_create_share_defaults_and_explicit_options_with_url(
    app: FastAPI,
    app_factory: Any,
    fake_share_service: FakeShareService,
) -> None:
    created_tree = await post(app, "/api/v1/trees", json={"name": "Familia"})
    tree_id = created_tree.json()["tree"]["id"]

    default_response = await post(app, f"/api/v1/trees/{tree_id}/shares")
    assert default_response.status_code == 201
    body = default_response.json()
    assert set(body) == {"share"}
    share = body["share"]
    assert set(share) == {
        "id",
        "tree_id",
        "role",
        "redact_living",
        "token",
        "url",
        "created_at",
        "expires_at",
        "revoked_at",
    }
    assert share["role"] == "viewer"
    assert share["redact_living"] is True
    assert share["expires_at"] is None
    assert share["revoked_at"] is None
    assert share["tree_id"] == tree_id
    assert share["url"] == f"http://localhost:8080/share/{share['token']}"
    assert len(share["token"]) >= 40

    method, kwargs = fake_share_service.calls[-1]
    assert method == "create_share"
    assert kwargs == {
        "tree_id": UUID(share["tree_id"]),
        "role": "viewer",
        "redact_living": True,
        "expires_in_days": None,
    }

    custom_app = app_factory(public_base_url="https://tree.example/")
    created_tree_custom = await post(
        custom_app, "/api/v1/trees", json={"name": "Otra"}
    )
    custom_tree_id = created_tree_custom.json()["tree"]["id"]
    explicit = await post(
        custom_app,
        f"/api/v1/trees/{custom_tree_id}/shares",
        json={
            "role": "editor",
            "redact_living": False,
            "expires_in_days": 7,
        },
    )
    assert explicit.status_code == 201
    explicit_share = explicit.json()["share"]
    assert explicit_share["role"] == "editor"
    assert explicit_share["redact_living"] is False
    assert explicit_share["expires_at"] is not None
    assert explicit_share["url"] == (
        f"https://tree.example/share/{explicit_share['token']}"
    )


async def test_list_and_revoke_share_links(
    app: FastAPI, fake_share_service: FakeShareService
) -> None:
    tree_id = (await post(app, "/api/v1/trees", json={})).json()["tree"]["id"]
    created = await post(app, f"/api/v1/trees/{tree_id}/shares")
    share = created.json()["share"]

    listed = await get(app, f"/api/v1/trees/{tree_id}/shares")
    assert listed.status_code == 200
    shares = listed.json()["shares"]
    assert [item["id"] for item in shares] == [share["id"]]

    revoked = await delete(
        app, f"/api/v1/trees/{tree_id}/shares/{share['id']}"
    )
    assert revoked.status_code == 200
    revoked_body = revoked.json()
    assert revoked_body["id"] == share["id"]
    assert revoked_body["revoked_at"] is not None

    again = await delete(
        app, f"/api/v1/trees/{tree_id}/shares/{share['id']}"
    )
    assert again.status_code == 200
    assert again.json()["revoked_at"] == revoked_body["revoked_at"]

    other_tree_id = (await post(app, "/api/v1/trees", json={})).json()["tree"][
        "id"
    ]
    missing = await delete(
        app, f"/api/v1/trees/{other_tree_id}/shares/{share['id']}"
    )
    _assert_problem(
        missing,
        status=404,
        title="Not Found",
        code="share_not_found",
    )


async def test_shared_tree_get_and_mutations_via_editor_and_viewer(
    app: FastAPI, fake_share_service: FakeShareService
) -> None:
    tree_id = (await post(app, "/api/v1/trees", json={"name": "Compartido"})).json()[
        "tree"
    ]["id"]
    tree_uuid = UUID(tree_id)
    editor = fake_share_service.seed_share(
        tree_uuid, role=ShareRole.EDITOR, redact_living=True
    )
    viewer = fake_share_service.seed_share(
        tree_uuid, role=ShareRole.VIEWER, redact_living=False
    )

    viewer_tree = await get(app, f"/api/v1/share/{viewer.token}")
    assert viewer_tree.status_code == 200
    view = viewer_tree.json()
    assert set(view) == {
        "tree",
        "persons",
        "unions",
        "links",
        "role",
        "redacted_person_ids",
        "policy",
    }
    assert view["role"] == "viewer"
    assert view["policy"] == {"redact_living": False}
    assert view["redacted_person_ids"] == []
    assert view["tree"]["id"] == tree_id

    editor_tree = await get(app, f"/api/v1/share/{editor.token}")
    assert editor_tree.status_code == 200
    assert editor_tree.json()["role"] == "editor"
    assert editor_tree.json()["policy"] == {"redact_living": True}

    viewer_quick = await post(
        app,
        f"/api/v1/share/{viewer.token}/persons/quick",
        json={"display_name": "No permitido"},
    )
    _assert_problem(
        viewer_quick,
        status=403,
        title="Forbidden",
        code="forbidden",
    )
    viewer_update = await patch(
        app,
        f"/api/v1/share/{viewer.token}/persons/{uuid4()}",
        json={"display_name": "X"},
    )
    _assert_problem(
        viewer_update,
        status=403,
        title="Forbidden",
        code="forbidden",
    )

    created = await post(
        app,
        f"/api/v1/share/{editor.token}/persons/quick",
        json={"display_name": "Nueva", "position": {"x": 1, "y": 2}},
    )
    assert created.status_code == 201
    person = created.json()["person"]
    person_id = person["id"]
    assert person["display_name"] == "Nueva"
    assert person["position"] == {"x": 1.0, "y": 2.0}

    updated = await patch(
        app,
        f"/api/v1/share/{editor.token}/persons/{person_id}",
        json={"display_name": "Renombrada", "notes": "Privado"},
    )
    assert updated.status_code == 200
    assert updated.json()["person"]["display_name"] == "Renombrada"
    assert updated.json()["person"]["notes"] is None

    deleted = await delete(
        app, f"/api/v1/share/{editor.token}/persons/{person_id}"
    )
    assert deleted.status_code == 200
    assert deleted.json()["deleted_person_id"] == person_id

    other_id = str(uuid4())
    link = await post(
        app,
        f"/api/v1/share/{editor.token}/links",
        json={
            "kind": "partner",
            "person_id": person_id,
            "other_person_id": other_id,
        },
    )
    assert link.status_code == 201
    link_id = link.json()["link"]["id"]

    deleted_link = await delete(
        app, f"/api/v1/share/{editor.token}/links/{link_id}"
    )
    assert deleted_link.status_code == 200
    assert deleted_link.json()["deleted_link_id"] == link_id

    undone = await post(
        app, f"/api/v1/share/{editor.token}/undo/undo-token-1"
    )
    assert undone.status_code == 200
    assert undone.json() == {
        "undone": True,
        "action": "quick_create",
        "tree_id": tree_id,
    }


async def test_sharing_request_validation_returns_422(app: FastAPI) -> None:
    tree_id = (await post(app, "/api/v1/trees", json={})).json()["tree"]["id"]
    assert (
        await post(
            app,
            f"/api/v1/trees/{tree_id}/shares",
            json={"extra": 1},
        )
    ).status_code == 422
    assert (
        await post(
            app,
            f"/api/v1/trees/{tree_id}/shares",
            json={"role": "owner"},
        )
    ).status_code == 422
    assert (
        await post(
            app,
            f"/api/v1/trees/{tree_id}/shares",
            json={"expires_in_days": 0},
        )
    ).status_code == 422
    assert (
        await post(
            app,
            f"/api/v1/trees/{tree_id}/shares",
            json={"expires_in_days": 3651},
        )
    ).status_code == 422

    token = "tok-validation"
    bad_update = await patch(
        app,
        f"/api/v1/share/{token}/persons/{uuid4()}",
        json={"display_name": None},
    )
    assert bad_update.status_code == 422
    assert bad_update.headers["content-type"].startswith(
        "application/problem+json"
    )

    quick_missing_relation = await post(
        app,
        f"/api/v1/share/{token}/persons/quick",
        json={"relative_to_person_id": str(uuid4())},
    )
    assert quick_missing_relation.status_code == 422

    bad_link = await post(
        app,
        f"/api/v1/share/{token}/links",
        json={
            "kind": "sibling",
            "person_id": str(uuid4()),
            "other_person_id": str(uuid4()),
        },
    )
    assert bad_link.status_code == 422

    bad_share_id = await delete(
        app, f"/api/v1/trees/{tree_id}/shares/not-a-uuid"
    )
    assert bad_share_id.status_code == 422


async def test_sharing_errors_map_to_problem_details_with_codes(
    app_factory: Any,
    fake_share_service: FakeShareService,
) -> None:
    app = app_factory()
    tree_created = await post(app, "/api/v1/trees", json={"name": "Familia"})
    tree_id = tree_created.json()["tree"]["id"]

    # Unknown tokens auto-resolve in the fake; force a real 404.
    fake_share_service.token_errors["does-not-exist"] = NotFoundError(
        "Share link not found", code="share_not_found"
    )
    missing = await get(app, "/api/v1/share/does-not-exist")
    _assert_problem(
        missing,
        status=404,
        title="Not Found",
        code="share_not_found",
    )

    fake_share_service.token_errors["expired"] = ShareExpiredError(
        "Share link has expired", code="share_expired"
    )
    expired = await get(app, "/api/v1/share/expired")
    _assert_problem(
        expired,
        status=410,
        title="Gone",
        code="share_expired",
    )

    fake_share_service.token_errors["revoked"] = ShareRevokedError(
        "Share link has been revoked", code="share_revoked"
    )
    revoked = await get(app, "/api/v1/share/revoked")
    _assert_problem(
        revoked,
        status=410,
        title="Gone",
        code="share_revoked",
    )

    viewer = fake_share_service.seed_share(
        UUID(tree_id),
        role=ShareRole.VIEWER,
        redact_living=True,
    )
    forbidden = await post(
        app,
        f"/api/v1/share/{viewer.token}/persons/quick",
        json={"display_name": "X"},
    )
    _assert_problem(
        forbidden,
        status=403,
        title="Forbidden",
        code="forbidden",
    )

    fake_share_service.errors["create_share"] = ValidationError("bad share")
    invalid = await post(app, f"/api/v1/trees/{tree_id}/shares", json={})
    _assert_problem(
        invalid,
        status=422,
        title="Unprocessable Entity",
        code="validation_error",
    )


def test_wiring_share_service_from_resources_and_injected_service(
    fake_service: FakeTreeService,
    fake_share_service: FakeShareService,
) -> None:
    default_app = create_app(
        settings=Settings(_env_file=None),
        readiness_service=ReadinessService([]),
    )
    assert isinstance(default_app.state.share_service, ShareService)
    assert default_app.state.share_service is not None

    injected_app = create_app(
        settings=Settings(_env_file=None),
        readiness_service=ReadinessService([]),
        tree_service=fake_service,
        share_service=fake_share_service,
    )
    assert injected_app.state.share_service is fake_share_service
    assert injected_app.state.database_resources is None


def test_share_link_seed_helper_defaults() -> None:
    tree_service = FakeTreeService()
    service = FakeShareService(tree_service)
    share = service.seed_share(uuid4(), expires_at=NOW + timedelta(days=1))
    assert isinstance(share, ShareLink)
    assert share.role is ShareRole.EDITOR
    assert share.redact_living is True
