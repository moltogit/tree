"""HTTP contract tests for media and source citation endpoints (W2-M3)."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI

from tests.contract.conftest import FakeMediaService, FakeSourceService
from tests.contract.http_helpers import delete, get, post
from tree_app.application.ports.storage import StorageUnavailableError
from tree_app.domain import NotFoundError, ValidationError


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


async def test_media_and_sources_operation_ids_paths_and_tags(
    app: FastAPI, contract_doc: dict[str, Any]
) -> None:
    spec = app.openapi()
    expected = {
        ("/api/v1/trees/{tree_id}/media/uploads", "post"): "createMediaUpload",
        (
            "/api/v1/trees/{tree_id}/media/{media_id}/complete",
            "post",
        ): "completeMediaUpload",
        ("/api/v1/trees/{tree_id}/media", "get"): "listMedia",
        ("/api/v1/media/{media_id}/content", "get"): "getMediaContent",
        ("/api/v1/trees/{tree_id}/sources", "get"): "listSourceCitations",
        ("/api/v1/trees/{tree_id}/sources", "post"): "createSourceCitation",
        ("/api/v1/sources/{source_id}", "delete"): "deleteSourceCitation",
    }
    for (path, method), operation_id in expected.items():
        operation = spec["paths"][path][method]
        assert operation["operationId"] == operation_id
        expected_tag = "media" if "/media" in path else "sources"
        assert operation.get("tags") == [expected_tag]
        contract_path = path.removeprefix("/api/v1")
        assert contract_doc["paths"][contract_path][method][
            "operationId"
        ] == operation_id
    assert spec["paths"]["/api/v1/trees/{tree_id}/media/uploads"]["post"][
        "responses"
    ].get("201")
    assert spec["paths"]["/api/v1/trees/{tree_id}/sources"]["post"][
        "responses"
    ].get("201")


async def test_media_upload_flow_contract(
    app: FastAPI, fake_media_service: FakeMediaService
) -> None:
    tree_id = (await post(app, "/api/v1/trees", json={})).json()["tree"]["id"]
    person_id = (await post(app, f"/api/v1/trees/{tree_id}/persons/quick", json={})).json()[
        "person"
    ]["id"]

    ticket_response = await post(
        app,
        f"/api/v1/trees/{tree_id}/media/uploads",
        json={
            "filename": "foto.png",
            "content_type": "image/png",
            "size_bytes": 4,
            "person_id": person_id,
            "role": "avatar",
        },
    )
    assert ticket_response.status_code == 201
    ticket = ticket_response.json()
    assert set(ticket) == {
        "media_id",
        "upload_url",
        "method",
        "headers",
        "expires_at",
    }
    assert ticket["method"] == "PUT"
    assert ticket["headers"] == {"Content-Type": "image/png"}
    assert ticket["upload_url"].startswith("http://localhost:9000/")

    media_uuid = UUID(ticket["media_id"])
    fake_media_service.put_object(media_uuid, b"foto")

    complete = await post(
        app,
        f"/api/v1/trees/{tree_id}/media/{ticket['media_id']}/complete",
        json={"person_id": person_id, "role": "avatar"},
    )
    assert complete.status_code == 200
    media = complete.json()
    assert set(media) == {
        "id",
        "tree_id",
        "person_id",
        "role",
        "filename",
        "content_type",
        "size_bytes",
        "created_at",
        "content_url",
    }
    assert media["id"] == ticket["media_id"]
    assert media["person_id"] == person_id
    assert media["role"] == "avatar"
    assert media["content_url"] == f"/api/v1/media/{ticket['media_id']}/content"

    no_body = await post(
        app, f"/api/v1/trees/{tree_id}/media/{ticket['media_id']}/complete"
    )
    assert no_body.status_code == 200
    assert no_body.json()["id"] == ticket["media_id"]

    listed = await get(app, f"/api/v1/trees/{tree_id}/media")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["media"]] == [ticket["media_id"]]
    filtered = await get(
        app, f"/api/v1/trees/{tree_id}/media?person_id={person_id}"
    )
    assert filtered.status_code == 200
    assert len(filtered.json()["media"]) == 1

    content = await get(app, f"/api/v1/media/{ticket['media_id']}/content")
    assert content.status_code == 200
    assert content.content == b"foto"
    assert content.headers["content-type"].startswith("image/png")
    assert content.headers["content-disposition"].startswith("inline; filename=")

    # Unknown media ids still return a valid binary response in the fake.
    synthetic = await get(app, f"/api/v1/media/{uuid4()}/content")
    assert synthetic.status_code == 200
    assert synthetic.headers["content-type"].startswith("application/octet-stream")


async def test_media_contract_error_cases(
    app_factory: Any,
    fake_service: Any,
) -> None:
    strict_media = FakeMediaService(fake_service, strict=True)
    app = app_factory(media_service=strict_media)
    fake_media_service = strict_media
    tree_id = (await post(app, "/api/v1/trees", json={})).json()["tree"]["id"]

    unsupported = await post(
        app,
        f"/api/v1/trees/{tree_id}/media/uploads",
        json={
            "filename": "nota.txt",
            "content_type": "text/plain",
            "size_bytes": 4,
        },
    )
    _assert_problem(
        unsupported,
        status=422,
        title="Unprocessable Entity",
        code="unsupported_media_type",
    )

    too_large = await post(
        app,
        f"/api/v1/trees/{tree_id}/media/uploads",
        json={
            "filename": "grande.png",
            "content_type": "image/png",
            "size_bytes": 26214401,
        },
    )
    _assert_problem(
        too_large,
        status=422,
        title="Unprocessable Entity",
        code="media_too_large",
    )

    zero_size = await post(
        app,
        f"/api/v1/trees/{tree_id}/media/uploads",
        json={
            "filename": "vacio.png",
            "content_type": "image/png",
            "size_bytes": 0,
        },
    )
    assert zero_size.status_code == 422

    ticket = await post(
        app,
        f"/api/v1/trees/{tree_id}/media/uploads",
        json={
            "filename": "sin-subir.png",
            "content_type": "image/png",
            "size_bytes": 4,
        },
    )
    media_id = ticket.json()["media_id"]
    not_uploaded = await post(
        app, f"/api/v1/trees/{tree_id}/media/{media_id}/complete"
    )
    _assert_problem(
        not_uploaded,
        status=409,
        title="Conflict",
        code="media_not_uploaded",
    )

    missing_complete = await post(
        app, f"/api/v1/trees/{tree_id}/media/{uuid4()}/complete"
    )
    _assert_problem(
        missing_complete,
        status=404,
        title="Not Found",
        code="media_not_found",
    )

    fake_media_service.errors["get_media_content"] = NotFoundError(
        "Media not found", code="media_not_found"
    )
    missing_content = await get(app, f"/api/v1/media/{uuid4()}/content")
    _assert_problem(
        missing_content,
        status=404,
        title="Not Found",
        code="media_not_found",
    )
    fake_media_service.errors.pop("get_media_content")

    fake_media_service.errors["create_upload_ticket"] = StorageUnavailableError(
        "storage down"
    )
    unavailable = await post(
        app,
        f"/api/v1/trees/{tree_id}/media/uploads",
        json={
            "filename": "foto.png",
            "content_type": "image/png",
            "size_bytes": 4,
        },
    )
    _assert_problem(
        unavailable,
        status=503,
        title="Service Unavailable",
        code="storage_unavailable",
    )


async def test_sources_contract_flow_and_errors(
    app: FastAPI, fake_source_service: FakeSourceService
) -> None:
    tree_id = (await post(app, "/api/v1/trees", json={})).json()["tree"]["id"]
    person_id = (await post(app, f"/api/v1/trees/{tree_id}/persons/quick", json={})).json()[
        "person"
    ]["id"]
    media_id = str(uuid4())

    created = await post(
        app,
        f"/api/v1/trees/{tree_id}/sources",
        json={
            "person_id": person_id,
            "media_object_id": media_id,
            "title": "Acta",
            "url": "https://example.com/acta",
            "citation_text": "Registro civil",
        },
    )
    assert created.status_code == 201
    source = created.json()
    assert set(source) == {
        "id",
        "tree_id",
        "person_id",
        "media_object_id",
        "title",
        "url",
        "citation_text",
        "created_at",
        "updated_at",
    }
    assert source["person_id"] == person_id
    assert source["media_object_id"] == media_id

    listed = await get(app, f"/api/v1/trees/{tree_id}/sources")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["sources"]] == [source["id"]]
    filtered = await get(
        app, f"/api/v1/trees/{tree_id}/sources?person_id={person_id}"
    )
    assert filtered.status_code == 200
    assert len(filtered.json()["sources"]) == 1

    too_long_title = await post(
        app,
        f"/api/v1/trees/{tree_id}/sources",
        json={"title": "x" * 301},
    )
    assert too_long_title.status_code == 422

    fake_source_service.errors["create_source"] = ValidationError(
        "Source title must not be empty", code="invalid_source_title"
    )
    injected = await post(
        app, f"/api/v1/trees/{tree_id}/sources", json={"title": "Acta"}
    )
    _assert_problem(
        injected,
        status=422,
        title="Unprocessable Entity",
        code="invalid_source_title",
    )
    fake_source_service.errors.pop("create_source")

    deleted = await delete(app, f"/api/v1/sources/{source['id']}")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted_source_id": source["id"]}

    missing = await delete(app, f"/api/v1/sources/{source['id']}")
    _assert_problem(
        missing,
        status=404,
        title="Not Found",
        code="source_not_found",
    )
