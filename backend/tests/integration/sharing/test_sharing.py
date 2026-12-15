"""End-to-end integration tests for sharing and living-person redaction."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy import delete as sa_delete
from sqlalchemy import update

from tests.contract.http_helpers import delete, get, patch, post
from tests.fakes import FakeChecker
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain import NotFoundError, ValidationError
from tree_app.domain.value_objects.readiness import CheckState
from tree_app.infrastructure.auth.service import ShareService
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.models import ShareLinkModel, TreeModel
from tree_app.infrastructure.db.wiring import DatabaseResources
from tree_app.infrastructure.http import create_app


@pytest.fixture
def sharing_app(
    db: DatabaseResources, database_url: str
) -> Iterator[tuple[FastAPI, ShareService, Settings]]:
    settings = Settings(
        env="test",
        database_url=database_url,
        database_pool_size=2,
        database_echo=False,
        public_base_url="https://tree.example",
    )
    share_service = ShareService(
        db.session_factory, db.tree_service, settings
    )
    app = create_app(
        settings=settings,
        readiness_service=ReadinessService(
            [FakeChecker("database", CheckState.OK)]
        ),
        tree_service=db.tree_service,
        share_service=share_service,
    )
    yield app, share_service, settings


async def _create_tree(app: FastAPI, name: str = "Familia") -> tuple[str, str]:
    response = await post(app, "/api/v1/trees", json={"name": name})
    assert response.status_code == 201
    payload = response.json()
    return payload["tree"]["id"], payload["root_person"]["id"]


def _assert_problem(
    response: object, *, status: int, title: str, code: str
) -> None:
    assert response.status_code == status  # type: ignore[attr-defined]
    assert response.headers["content-type"].startswith(  # type: ignore[attr-defined]
        "application/problem+json"
    )
    body = response.json()  # type: ignore[attr-defined]
    assert body["title"] == title
    assert body["status"] == status
    assert body["code"] == code


async def test_create_share_defaults_list_and_revoke(
    sharing_app: tuple[FastAPI, ShareService, Settings],
    db: DatabaseResources,
) -> None:
    app, share_service, _ = sharing_app
    tree_id, _ = await _create_tree(app)
    tree_uuid = UUID(tree_id)

    created = await post(app, f"/api/v1/trees/{tree_id}/shares")
    assert created.status_code == 201
    share = created.json()["share"]
    assert share["tree_id"] == tree_id
    assert share["role"] == "viewer"
    assert share["redact_living"] is True
    assert share["expires_at"] is None
    assert share["revoked_at"] is None
    assert len(share["token"]) >= 40
    assert share["url"] == f"https://tree.example/share/{share['token']}"

    await asyncio.sleep(0.01)
    explicit = await post(
        app,
        f"/api/v1/trees/{tree_id}/shares",
        json={
            "role": "editor",
            "redact_living": False,
            "expires_in_days": 30,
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
    expires_at = datetime.fromisoformat(explicit_share["expires_at"])
    assert expires_at > datetime.now(UTC)

    listed = await get(app, f"/api/v1/trees/{tree_id}/shares")
    assert listed.status_code == 200
    shares = listed.json()["shares"]
    assert [item["id"] for item in shares] == [
        explicit_share["id"],
        share["id"],
    ]

    revoked = await delete(
        app, f"/api/v1/trees/{tree_id}/shares/{share['id']}"
    )
    assert revoked.status_code == 200
    revoked_body = revoked.json()
    assert revoked_body["revoked_at"] is not None

    # Revocation is idempotent: the original timestamp is preserved.
    again = await delete(
        app, f"/api/v1/trees/{tree_id}/shares/{share['id']}"
    )
    assert again.status_code == 200
    assert again.json()["revoked_at"] == revoked_body["revoked_at"]

    other_tree_id, _ = await _create_tree(app, "Otro")
    mismatch = await delete(
        app, f"/api/v1/trees/{other_tree_id}/shares/{share['id']}"
    )
    _assert_problem(
        mismatch, status=404, title="Not Found", code="share_not_found"
    )

    with pytest.raises(ValidationError):
        await share_service.create_share(tree_uuid, role="owner")
    with pytest.raises(ValidationError):
        await share_service.create_share(tree_uuid, expires_in_days=0)
    with pytest.raises(ValidationError):
        await share_service.create_share(tree_uuid, expires_in_days=3651)
    with pytest.raises(NotFoundError):
        await share_service.create_share(uuid4())
    with pytest.raises(NotFoundError):
        await share_service.list_shares(uuid4())

    # Deleting the tree cascades to its share links.
    tree_to_delete, _ = await _create_tree(app, "Borrar")
    cascade_share = await share_service.create_share(UUID(tree_to_delete))
    async with db.engine.begin() as connection:
        await connection.execute(
            sa_delete(TreeModel).where(TreeModel.id == UUID(tree_to_delete))
        )
    with pytest.raises(NotFoundError):
        await share_service.resolve_active_share(cascade_share.token)


async def test_share_token_errors_missing_revoked_and_expired(
    sharing_app: tuple[FastAPI, ShareService, Settings],
    db: DatabaseResources,
) -> None:
    app, share_service, _ = sharing_app
    tree_id, _ = await _create_tree(app)
    tree_uuid = UUID(tree_id)

    missing = await get(app, "/api/v1/share/does-not-exist")
    _assert_problem(
        missing, status=404, title="Not Found", code="share_not_found"
    )
    too_long = await get(app, f"/api/v1/share/{'x' * 200}")
    _assert_problem(
        too_long, status=404, title="Not Found", code="share_not_found"
    )
    with pytest.raises(NotFoundError) as exc_info:
        await share_service.resolve_active_share("")
    assert exc_info.value.code == "share_not_found"

    revoked = await share_service.create_share(tree_uuid)
    revoke_response = await delete(
        app, f"/api/v1/trees/{tree_id}/shares/{revoked.id}"
    )
    assert revoke_response.status_code == 200
    revoked_response = await get(app, f"/api/v1/share/{revoked.token}")
    _assert_problem(
        revoked_response, status=410, title="Gone", code="share_revoked"
    )

    expired = await share_service.create_share(tree_uuid, expires_in_days=1)
    now = datetime.now(UTC)
    async with db.engine.begin() as connection:
        await connection.execute(
            update(ShareLinkModel)
            .where(ShareLinkModel.id == expired.id)
            .values(
                created_at=now - timedelta(days=2),
                expires_at=now - timedelta(days=1),
            )
        )
    expired_response = await get(app, f"/api/v1/share/{expired.token}")
    _assert_problem(
        expired_response, status=410, title="Gone", code="share_expired"
    )


async def test_shared_tree_redacts_living_and_preserves_deceased_and_links(
    sharing_app: tuple[FastAPI, ShareService, Settings],
) -> None:
    app, share_service, _ = sharing_app
    tree_id, root_id = await _create_tree(app)
    tree_uuid = UUID(tree_id)

    root_update = await patch(
        app,
        f"/api/v1/persons/{root_id}",
        json={
            "display_name": "Ana Viva",
            "gender": "female",
            "birth_date": {"raw": "1940"},
            "birth_place": "Rosario",
            "notes": "nota privada",
            "position": {"x": 10, "y": 20},
        },
    )
    assert root_update.status_code == 200

    child_quick = await post(
        app,
        f"/api/v1/trees/{tree_id}/persons/quick",
        json={
            "display_name": "Bisabuelo Fallecido",
            "relative_to_person_id": root_id,
            "relation_kind": "child",
        },
    )
    assert child_quick.status_code == 201
    child_id = child_quick.json()["person"]["id"]
    child_update = await patch(
        app,
        f"/api/v1/persons/{child_id}",
        json={
            "gender": "male",
            "birth_date": {"raw": "1970"},
            "death_date": {"raw": "2020"},
            "birth_place": "Buenos Aires",
            "death_place": "Córdoba",
            "notes": "nota fallecido",
        },
    )
    assert child_update.status_code == 200

    share = await share_service.create_share(tree_uuid)
    response = await get(app, f"/api/v1/share/{share.token}")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "tree",
        "persons",
        "unions",
        "links",
        "role",
        "redacted_person_ids",
        "policy",
    }
    assert body["role"] == "viewer"
    assert body["policy"] == {"redact_living": True}
    assert body["redacted_person_ids"] == [root_id]

    persons_by_id = {person["id"]: person for person in body["persons"]}
    assert set(persons_by_id) == {root_id, child_id}

    redacted_root = persons_by_id[root_id]
    assert redacted_root["id"] == root_id
    assert redacted_root["tree_id"] == tree_id
    assert redacted_root["display_name"] == "Ana Viva"
    assert redacted_root["gender"] == "female"
    assert redacted_root["position"] == {"x": 10.0, "y": 20.0}
    assert redacted_root["birth_date"] is None
    assert redacted_root["death_date"] is None
    assert redacted_root["birth_place"] is None
    assert redacted_root["death_place"] is None
    assert redacted_root["notes"] is None
    assert redacted_root["is_living"] is True

    deceased_child = persons_by_id[child_id]
    assert deceased_child["display_name"] == "Bisabuelo Fallecido"
    assert deceased_child["birth_date"]["raw"] == "1970"
    assert deceased_child["death_date"]["raw"] == "2020"
    assert deceased_child["birth_place"] == "Buenos Aires"
    assert deceased_child["death_place"] == "Córdoba"
    assert deceased_child["notes"] == "nota fallecido"
    assert deceased_child["is_living"] is False

    # The shared view keeps the same links/unions as the regular subgraph.
    normal_subgraph = await get(app, f"/api/v1/trees/{tree_id}/subgraph")
    assert normal_subgraph.status_code == 200
    normal_body = normal_subgraph.json()
    assert body["unions"] == normal_body["unions"]
    assert body["links"] == normal_body["links"]
    assert [p["id"] for p in body["persons"]] == [
        p["id"] for p in normal_body["persons"]
    ]

    # Redaction never mutates the stored tree data.
    normal_root = await get(app, f"/api/v1/persons/{root_id}")
    assert normal_root.status_code == 200
    assert normal_root.json()["birth_place"] == "Rosario"
    assert normal_root.json()["notes"] == "nota privada"
    assert normal_root.json()["birth_date"]["raw"] == "1940"

    # redact_living=false exposes the full profile.
    open_share = await share_service.create_share(
        tree_uuid, redact_living=False
    )
    open_response = await get(app, f"/api/v1/share/{open_share.token}")
    assert open_response.status_code == 200
    open_body = open_response.json()
    assert open_body["redacted_person_ids"] == []
    assert open_body["policy"] == {"redact_living": False}
    open_root = next(p for p in open_body["persons"] if p["id"] == root_id)
    assert open_root["birth_place"] == "Rosario"
    assert open_root["notes"] == "nota privada"
    assert open_root["birth_date"]["raw"] == "1940"


async def test_editor_share_mutations_redaction_viewer_forbidden_and_undo(
    sharing_app: tuple[FastAPI, ShareService, Settings],
) -> None:
    app, share_service, _ = sharing_app
    tree_id, root_id = await _create_tree(app)
    tree_uuid = UUID(tree_id)

    editor = await share_service.create_share(tree_uuid, role="editor")

    quick = await post(
        app,
        f"/api/v1/share/{editor.token}/persons/quick",
        json={
            "display_name": "Nieta",
            "position": {"x": 3, "y": 4},
            "relative_to_person_id": root_id,
            "relation_kind": "child",
        },
    )
    assert quick.status_code == 201
    quick_body = quick.json()
    child_id = quick_body["person"]["id"]
    quick_undo = quick_body["undo_token"]
    assert quick_body["person"]["display_name"] == "Nieta"
    assert quick_body["person"]["position"] == {"x": 3.0, "y": 4.0}
    assert len(quick_body["links"]) == 1
    assert quick_body["union"] is not None

    # Person created through the share is persisted in the real tree.
    normal_child = await get(app, f"/api/v1/persons/{child_id}")
    assert normal_child.status_code == 200
    assert normal_child.json()["display_name"] == "Nieta"
    normal_subgraph = await get(app, f"/api/v1/trees/{tree_id}/subgraph")
    assert child_id in [
        person["id"] for person in normal_subgraph.json()["persons"]
    ]

    updated = await patch(
        app,
        f"/api/v1/share/{editor.token}/persons/{root_id}",
        json={
            "display_name": "Abuela",
            "birth_date": {"raw": "1940"},
            "birth_place": "Rosario",
            "notes": "secreto",
        },
    )
    assert updated.status_code == 200
    updated_person = updated.json()["person"]
    assert updated_person["display_name"] == "Abuela"
    assert updated_person["birth_date"] is None
    assert updated_person["birth_place"] is None
    assert updated_person["notes"] is None
    assert updated.json()["undo_token"]

    stored_root = await get(app, f"/api/v1/persons/{root_id}")
    assert stored_root.json()["display_name"] == "Abuela"
    assert stored_root.json()["birth_date"]["raw"] == "1940"
    assert stored_root.json()["birth_place"] == "Rosario"
    assert stored_root.json()["notes"] == "secreto"

    other = await post(
        app,
        f"/api/v1/share/{editor.token}/persons/quick",
        json={"display_name": "Otra"},
    )
    assert other.status_code == 201
    other_id = other.json()["person"]["id"]

    link = await post(
        app,
        f"/api/v1/share/{editor.token}/links",
        json={
            "kind": "partner",
            "person_id": root_id,
            "other_person_id": other_id,
        },
    )
    assert link.status_code == 201
    link_id = link.json()["link"]["id"]

    deleted_link = await delete(
        app, f"/api/v1/share/{editor.token}/links/{link_id}"
    )
    assert deleted_link.status_code == 200
    link_delete_undo = deleted_link.json()["undo_token"]
    undo_link = await post(
        app,
        f"/api/v1/share/{editor.token}/undo/{link_delete_undo}",
    )
    assert undo_link.status_code == 200
    assert undo_link.json() == {
        "undone": True,
        "action": "delete_link",
        "tree_id": tree_id,
    }

    deleted_person = await delete(
        app, f"/api/v1/share/{editor.token}/persons/{other_id}"
    )
    assert deleted_person.status_code == 200
    assert deleted_person.json()["deleted_person_id"] == other_id
    assert (
        await get(app, f"/api/v1/persons/{other_id}")
    ).status_code == 404
    undo_delete = await post(
        app,
        f"/api/v1/share/{editor.token}/undo/{deleted_person.json()['undo_token']}",
    )
    assert undo_delete.status_code == 200
    assert undo_delete.json()["action"] == "delete_person"
    assert (
        await get(app, f"/api/v1/persons/{other_id}")
    ).status_code == 200

    undo_quick = await post(
        app, f"/api/v1/share/{editor.token}/undo/{quick_undo}"
    )
    assert undo_quick.status_code == 200
    assert undo_quick.json()["action"] == "quick_create"
    assert (await get(app, f"/api/v1/persons/{child_id}")).status_code == 404

    # Viewer links can read the tree but cannot mutate it.
    viewer = await share_service.create_share(tree_uuid)
    viewer_tree = await get(app, f"/api/v1/share/{viewer.token}")
    assert viewer_tree.status_code == 200
    assert viewer_tree.json()["role"] == "viewer"

    forbidden_quick = await post(
        app,
        f"/api/v1/share/{viewer.token}/persons/quick",
        json={"display_name": "Prohibida"},
    )
    _assert_problem(
        forbidden_quick, status=403, title="Forbidden", code="forbidden"
    )
    forbidden_update = await patch(
        app,
        f"/api/v1/share/{viewer.token}/persons/{root_id}",
        json={"display_name": "No"},
    )
    _assert_problem(
        forbidden_update, status=403, title="Forbidden", code="forbidden"
    )
    forbidden_delete = await delete(
        app, f"/api/v1/share/{viewer.token}/persons/{root_id}"
    )
    _assert_problem(
        forbidden_delete, status=403, title="Forbidden", code="forbidden"
    )

    # Editor with redact_living=false sees full fields in mutation responses.
    open_editor = await share_service.create_share(
        tree_uuid, role="editor", redact_living=False
    )
    open_update = await patch(
        app,
        f"/api/v1/share/{open_editor.token}/persons/{root_id}",
        json={"notes": "visible"},
    )
    assert open_update.status_code == 200
    open_person = open_update.json()["person"]
    assert open_person["notes"] == "visible"
    assert open_person["birth_place"] == "Rosario"
    assert open_person["birth_date"]["raw"] == "1940"


async def test_share_editor_cannot_mutate_person_of_another_tree(
    sharing_app: tuple[FastAPI, ShareService, Settings],
) -> None:
    app, share_service, _ = sharing_app
    tree_a, _ = await _create_tree(app, "A")
    tree_b, root_b = await _create_tree(app, "B")
    share_a = await share_service.create_share(
        UUID(tree_a), role="editor"
    )

    cross_update = await patch(
        app,
        f"/api/v1/share/{share_a.token}/persons/{root_b}",
        json={"display_name": "Hackeado"},
    )
    _assert_problem(
        cross_update, status=404, title="Not Found", code="not_found"
    )
    cross_delete = await delete(
        app, f"/api/v1/share/{share_a.token}/persons/{root_b}"
    )
    _assert_problem(
        cross_delete, status=404, title="Not Found", code="not_found"
    )
    root_b_after = await get(app, f"/api/v1/persons/{root_b}")
    assert root_b_after.json()["display_name"] == "Sin nombre"
    assert (await get(app, f"/api/v1/trees/{tree_b}")).status_code == 200
