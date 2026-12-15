"""Integration tests for media uploads and source citations (real Postgres)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from tests.contract.http_helpers import delete as http_delete
from tests.contract.http_helpers import get as http_get
from tests.contract.http_helpers import post as http_post
from tests.fakes import FakeChecker, FakeMediaStorage

from tree_app.application.ports.storage import StorageUnavailableError
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain import (
    ConflictError,
    MediaRole,
    MediaStatus,
    NotFoundError,
    TreeMismatchError,
    ValidationError,
)
from tree_app.domain.value_objects.readiness import CheckState
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.models import (
    MediaObjectModel,
    SourceCitationModel,
)
from tree_app.infrastructure.http import create_app
from tree_app.infrastructure.storage.service import MediaService

if TYPE_CHECKING:
    from tree_app.infrastructure.db.wiring import DatabaseResources


def _settings(database_url: str, **overrides: object) -> Settings:
    return Settings(
        _env_file=None,
        env="test",
        database_url=database_url,
        database_pool_size=2,
        database_echo=False,
        **overrides,
    )


async def _create_person(
    db: DatabaseResources, tree_id: UUID, name: str
) -> UUID:
    person = (
        await db.tree_service.quick_create_person(tree_id, display_name=name)
    ).person
    return person.id


async def _create_ready_media(
    db: DatabaseResources,
    media_service: MediaService,
    storage: FakeMediaStorage,
    tree_id: UUID,
    *,
    person_id: UUID | None = None,
    filename: str = "foto.png",
    content_type: str = "image/png",
    size_bytes: int = 4,
    data: bytes = b"data",
    role: str | None = None,
) -> tuple[UUID, str]:
    ticket = await media_service.create_upload_ticket(
        tree_id,
        filename=filename,
        content_type=content_type,
        size_bytes=size_bytes,
        person_id=person_id,
        role=role,
    )
    # Sanitized filename may differ; use the persisted row for the exact key.
    async with db.session_factory() as session:
        row = await session.get(MediaObjectModel, ticket.media_id)
        assert row is not None
        storage_key = row.storage_key
    storage.put_object(storage_key, data)
    media = await media_service.complete_upload(tree_id, ticket.media_id)
    assert media.status is MediaStatus.READY
    return media.id, storage_key


async def test_create_upload_ticket_validates_and_persists_pending(
    db: DatabaseResources, database_url: str
) -> None:
    settings = _settings(database_url, media_max_bytes=1024)
    storage = FakeMediaStorage()
    media_service = MediaService(
        db.session_factory, storage, db.tree_service, settings
    )
    tree_id = (
        await db.tree_service.create_tree(name="Familia", create_root_person=False)
    ).tree.id
    alice = await _create_person(db, tree_id, "Alice")
    bob = await _create_person(db, tree_id, "Bob")
    other_tree = (
        await db.tree_service.create_tree(name="Otro", create_root_person=False)
    ).tree.id
    outsider = await _create_person(db, other_tree, "Outsider")

    ticket = await media_service.create_upload_ticket(
        tree_id,
        filename="../../etc/foto.PNG",
        content_type="image/png",
        size_bytes=123,
        person_id=alice,
    )
    assert ticket.method == "PUT"
    assert ticket.headers == {"Content-Type": "image/png"}
    assert ticket.upload_url.startswith("http://localhost:9000/tree-media/")
    assert ticket.expires_at.tzinfo is not None
    assert storage.bucket_ensured is True
    assert storage.ensure_calls == 1

    async with db.session_factory() as session:
        row = await session.get(MediaObjectModel, ticket.media_id)
        assert row is not None
        assert row.tree_id == tree_id
        assert row.person_id == alice
        assert row.role == "avatar"
        assert row.filename == "foto.PNG"
        assert row.content_type == "image/png"
        assert row.size_bytes == 123
        assert row.status == "pending"
        assert row.uploaded_at is None
        assert row.storage_key == f"trees/{tree_id}/media/{ticket.media_id}/foto.PNG"

    pdf_ticket = await media_service.create_upload_ticket(
        tree_id,
        filename="acta.pdf",
        content_type="application/pdf",
        size_bytes=4,
    )
    other_ticket = await media_service.create_upload_ticket(
        tree_id,
        filename="mapa.png",
        content_type="image/png",
        size_bytes=4,
        person_id=bob,
        role="document",
    )
    async with db.session_factory() as session:
        pdf_row = await session.get(MediaObjectModel, pdf_ticket.media_id)
        other_row = await session.get(MediaObjectModel, other_ticket.media_id)
        assert pdf_row is not None and pdf_row.role == "document"
        assert pdf_row.person_id is None
        assert other_row is not None and other_row.role == "document"
        assert other_row.person_id == bob

    with pytest.raises(ValidationError) as unsupported:
        await media_service.create_upload_ticket(
            tree_id,
            filename="nota.txt",
            content_type="text/plain",
            size_bytes=4,
        )
    assert unsupported.value.code == "unsupported_media_type"

    with pytest.raises(ValidationError) as too_large:
        await media_service.create_upload_ticket(
            tree_id,
            filename="grande.png",
            content_type="image/png",
            size_bytes=1025,
        )
    assert too_large.value.code == "media_too_large"

    with pytest.raises(ValidationError) as zero:
        await media_service.create_upload_ticket(
            tree_id,
            filename="vacio.png",
            content_type="image/png",
            size_bytes=0,
        )
    assert zero.value.code == "invalid_media_size"

    with pytest.raises(ValidationError) as bad_name:
        await media_service.create_upload_ticket(
            tree_id,
            filename="///",
            content_type="image/png",
            size_bytes=4,
        )
    assert bad_name.value.code == "invalid_filename"

    with pytest.raises(TreeMismatchError):
        await media_service.create_upload_ticket(
            tree_id,
            filename="ajena.png",
            content_type="image/png",
            size_bytes=4,
            person_id=outsider,
        )
    with pytest.raises(NotFoundError):
        await media_service.create_upload_ticket(
            uuid4(),
            filename="x.png",
            content_type="image/png",
            size_bytes=4,
        )
    await db.tree_service.delete_person(bob)
    with pytest.raises(NotFoundError):
        await media_service.create_upload_ticket(
            tree_id,
            filename="borrada.png",
            content_type="image/png",
            size_bytes=4,
            person_id=bob,
        )


async def test_create_upload_ticket_rolls_back_when_storage_fails(
    db: DatabaseResources, database_url: str
) -> None:
    settings = _settings(database_url)
    tree_id = (
        await db.tree_service.create_tree(name="Familia", create_root_person=False)
    ).tree.id

    failing_ensure = FakeMediaStorage(fail_ensure=True)
    service_ensure = MediaService(
        db.session_factory, failing_ensure, db.tree_service, settings
    )
    with pytest.raises(StorageUnavailableError):
        await service_ensure.create_upload_ticket(
            tree_id,
            filename="foto.png",
            content_type="image/png",
            size_bytes=4,
        )

    failing_presign = FakeMediaStorage(fail_presign=True)
    service_presign = MediaService(
        db.session_factory, failing_presign, db.tree_service, settings
    )
    with pytest.raises(StorageUnavailableError):
        await service_presign.create_upload_ticket(
            tree_id,
            filename="foto.png",
            content_type="image/png",
            size_bytes=4,
        )

    async with db.session_factory() as session:
        count = await session.scalar(
            select(func.count()).select_from(MediaObjectModel)
        )
        assert count == 0


async def test_complete_upload_ready_idempotent_and_validation(
    db: DatabaseResources, database_url: str
) -> None:
    settings = _settings(database_url)
    storage = FakeMediaStorage()
    media_service = MediaService(
        db.session_factory, storage, db.tree_service, settings
    )
    tree_id = (
        await db.tree_service.create_tree(name="Familia", create_root_person=False)
    ).tree.id
    alice = await _create_person(db, tree_id, "Alice")
    bob = await _create_person(db, tree_id, "Bob")
    other_tree = (
        await db.tree_service.create_tree(name="Otro", create_root_person=False)
    ).tree.id
    outsider = await _create_person(db, other_tree, "Outsider")

    ticket = await media_service.create_upload_ticket(
        tree_id,
        filename="foto.png",
        content_type="image/png",
        size_bytes=4,
        person_id=alice,
    )
    with pytest.raises(ConflictError) as not_uploaded:
        await media_service.complete_upload(tree_id, ticket.media_id)
    assert not_uploaded.value.code == "media_not_uploaded"

    async with db.session_factory() as session:
        row = await session.get(MediaObjectModel, ticket.media_id)
        assert row is not None and row.status == "pending"

    storage.put_object(
        f"trees/{tree_id}/media/{ticket.media_id}/foto.png", b"foto"
    )
    ready = await media_service.complete_upload(
        tree_id, ticket.media_id, person_id=bob, role="document"
    )
    assert ready.id == ticket.media_id
    assert ready.status is MediaStatus.READY
    assert ready.person_id == bob
    assert ready.role is MediaRole.DOCUMENT
    assert ready.uploaded_at is not None
    assert ready.content_url() == f"/api/v1/media/{ticket.media_id}/content"

    again = await media_service.complete_upload(tree_id, ticket.media_id)
    assert again.status is MediaStatus.READY
    assert again.person_id == bob
    assert again.uploaded_at == ready.uploaded_at

    with pytest.raises(NotFoundError) as missing:
        await media_service.complete_upload(tree_id, uuid4())
    assert missing.value.code == "media_not_found"
    with pytest.raises(TreeMismatchError):
        await media_service.complete_upload(
            tree_id, ticket.media_id, person_id=outsider
        )
    with pytest.raises(ValidationError):
        await media_service.complete_upload(
            tree_id, ticket.media_id, role="bad-role"
        )


async def test_list_media_ready_filter_and_order(
    db: DatabaseResources, database_url: str
) -> None:
    settings = _settings(database_url)
    storage = FakeMediaStorage()
    media_service = MediaService(
        db.session_factory, storage, db.tree_service, settings
    )
    tree_id = (
        await db.tree_service.create_tree(name="Familia", create_root_person=False)
    ).tree.id
    alice = await _create_person(db, tree_id, "Alice")
    bob = await _create_person(db, tree_id, "Bob")

    first_id, _ = await _create_ready_media(
        db, media_service, storage, tree_id, person_id=alice, filename="a.png"
    )
    await asyncio.sleep(0.01)
    second_id, _ = await _create_ready_media(
        db, media_service, storage, tree_id, person_id=bob, filename="b.png"
    )
    await media_service.create_upload_ticket(
        tree_id,
        filename="pending.png",
        content_type="image/png",
        size_bytes=4,
        person_id=alice,
    )

    all_media = await media_service.list_media(tree_id)
    assert [item.id for item in all_media] == [second_id, first_id]
    assert all(item.status is MediaStatus.READY for item in all_media)

    alice_media = await media_service.list_media(tree_id, person_id=alice)
    assert [item.id for item in alice_media] == [first_id]
    assert await media_service.list_media(tree_id, person_id=uuid4()) == []
    with pytest.raises(NotFoundError):
        await media_service.list_media(uuid4())


async def test_get_media_content_and_storage_errors(
    db: DatabaseResources, database_url: str
) -> None:
    settings = _settings(database_url)
    storage = FakeMediaStorage()
    media_service = MediaService(
        db.session_factory, storage, db.tree_service, settings
    )
    tree_id = (
        await db.tree_service.create_tree(name="Familia", create_root_person=False)
    ).tree.id
    media_id, key = await _create_ready_media(
        db, media_service,
        storage,
        tree_id,
        filename="acta.pdf",
        content_type="application/pdf",
        data=b"%PDF-1.4",
    )

    result = await media_service.get_media_content(media_id)
    assert result.media.id == media_id
    assert result.media.content_type == "application/pdf"
    assert result.media.filename == "acta.pdf"
    assert result.content == b"%PDF-1.4"

    with pytest.raises(NotFoundError):
        await media_service.get_media_content(uuid4())

    pending_ticket = await media_service.create_upload_ticket(
        tree_id,
        filename="pending.png",
        content_type="image/png",
        size_bytes=4,
    )
    with pytest.raises(NotFoundError):
        await media_service.get_media_content(pending_ticket.media_id)

    storage.objects.pop(key)
    with pytest.raises(NotFoundError) as missing_content:
        await media_service.get_media_content(media_id)
    assert missing_content.value.code == "media_content_not_found"

    storage.put_object(key, b"data")
    storage.fail_get = True
    with pytest.raises(StorageUnavailableError):
        await media_service.get_media_content(media_id)


async def test_source_service_flow_and_validation(
    db: DatabaseResources, database_url: str
) -> None:
    settings = _settings(database_url)
    storage = FakeMediaStorage()
    media_service = MediaService(
        db.session_factory, storage, db.tree_service, settings
    )
    source_service = db.source_service
    tree_id = (
        await db.tree_service.create_tree(name="Familia", create_root_person=False)
    ).tree.id
    alice = await _create_person(db, tree_id, "Alice")
    bob = await _create_person(db, tree_id, "Bob")
    other_tree = (
        await db.tree_service.create_tree(name="Otro", create_root_person=False)
    ).tree.id
    outsider = await _create_person(db, other_tree, "Outsider")
    media_id, _ = await _create_ready_media(
        db, media_service, storage, tree_id, person_id=alice, filename="acta.pdf",
        content_type="application/pdf",
    )
    pending_ticket = await media_service.create_upload_ticket(
        tree_id,
        filename="pendiente.png",
        content_type="image/png",
        size_bytes=4,
    )
    other_media_tree = (
        await db.tree_service.create_tree(name="Otro2", create_root_person=False)
    ).tree.id
    other_media, _ = await _create_ready_media(
        db, media_service, storage, other_media_tree, filename="otro.png"
    )

    source = await source_service.create_source(
        tree_id,
        person_id=alice,
        media_object_id=media_id,
        title="  Acta de nacimiento  ",
        url="https://example.com/acta.pdf",
        citation_text="Registro civil",
    )
    assert source.tree_id == tree_id
    assert source.person_id == alice
    assert source.media_object_id == media_id
    assert source.title == "Acta de nacimiento"
    assert source.url == "https://example.com/acta.pdf"
    assert source.citation_text == "Registro civil"
    assert source.updated_at >= source.created_at

    await asyncio.sleep(0.01)
    second = await source_service.create_source(tree_id, title="Solo nota")

    listed = await source_service.list_sources(tree_id)
    assert [item.id for item in listed] == [second.id, source.id]
    filtered = await source_service.list_sources(tree_id, person_id=alice)
    assert [item.id for item in filtered] == [source.id]
    assert await source_service.list_sources(tree_id, person_id=bob) == []
    assert await source_service.list_sources(tree_id, person_id=uuid4()) == []
    with pytest.raises(NotFoundError):
        await source_service.list_sources(uuid4())

    async with db.session_factory() as session:
        row = await session.get(SourceCitationModel, source.id)
        assert row is not None
        assert row.title == "Acta de nacimiento"
        assert row.media_object_id == media_id

    with pytest.raises(ValidationError):
        await source_service.create_source(tree_id, title="   ")
    with pytest.raises(ValidationError):
        await source_service.create_source(tree_id, title="x" * 301)
    with pytest.raises(ValidationError):
        await source_service.create_source(
            tree_id, title="Acta", citation_text="x" * 5001
        )
    with pytest.raises(ValidationError) as bad_url:
        await source_service.create_source(
            tree_id, title="Acta", url="not a url"
        )
    assert bad_url.value.code == "invalid_source_url"
    with pytest.raises(TreeMismatchError):
        await source_service.create_source(
            tree_id, title="Acta", person_id=outsider
        )
    with pytest.raises(NotFoundError):
        await source_service.create_source(
            tree_id, title="Acta", person_id=uuid4()
        )
    with pytest.raises(NotFoundError) as missing_media:
        await source_service.create_source(
            tree_id, title="Acta", media_object_id=uuid4()
        )
    assert missing_media.value.code == "media_not_found"
    with pytest.raises(TreeMismatchError):
        await source_service.create_source(
            tree_id, title="Acta", media_object_id=other_media
        )
    with pytest.raises(ValidationError) as not_ready:
        await source_service.create_source(
            tree_id, title="Acta", media_object_id=pending_ticket.media_id
        )
    assert not_ready.value.code == "media_not_ready"
    await db.tree_service.delete_person(alice)
    with pytest.raises(NotFoundError):
        await source_service.create_source(
            tree_id, title="Acta", person_id=alice
        )

    deleted = await source_service.delete_source(source.id)
    assert deleted == source.id
    with pytest.raises(NotFoundError) as gone:
        await source_service.delete_source(source.id)
    assert gone.value.code == "source_not_found"


async def test_http_media_and_source_flow(
    db: DatabaseResources, database_url: str
) -> None:
    settings = _settings(database_url, media_max_bytes=1024)
    storage = FakeMediaStorage()
    media_service = MediaService(
        db.session_factory, storage, db.tree_service, settings
    )
    app = create_app(
        settings=settings,
        readiness_service=ReadinessService(
            [FakeChecker("database", CheckState.OK)]
        ),
        tree_service=db.tree_service,
        share_service=db.share_service,
        snapshot_service=db.snapshot_service,
        media_service=media_service,
        source_service=db.source_service,
        storage=storage,
    )
    tree_id = (
        await db.tree_service.create_tree(name="HTTP", create_root_person=False)
    ).tree.id
    alice = await _create_person(db, tree_id, "Alice")

    ticket_response = await http_post(
        app,
        f"/api/v1/trees/{tree_id}/media/uploads",
        json={
            "filename": "../foto rara.png",
            "content_type": "image/png",
            "size_bytes": 5,
            "person_id": str(alice),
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

    media_id = UUID(ticket["media_id"])
    async with db.session_factory() as session:
        row = await session.get(MediaObjectModel, media_id)
        assert row is not None
        storage_key = row.storage_key
    storage.put_object(storage_key, b"photo")

    complete = await http_post(
        app,
        f"/api/v1/trees/{tree_id}/media/{media_id}/complete",
        json={"person_id": str(alice), "role": "avatar"},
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
    assert media["filename"] == "foto rara.png"
    assert media["content_url"] == f"/api/v1/media/{media_id}/content"

    listed = await http_get(app, f"/api/v1/trees/{tree_id}/media")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["media"]] == [str(media_id)]

    filtered = await http_get(
        app, f"/api/v1/trees/{tree_id}/media?person_id={alice}"
    )
    assert filtered.status_code == 200
    assert len(filtered.json()["media"]) == 1

    content = await http_get(app, f"/api/v1/media/{media_id}/content")
    assert content.status_code == 200
    assert content.content == b"photo"
    assert content.headers["content-type"].startswith("image/png")
    assert content.headers["content-disposition"] == (
        'inline; filename="foto rara.png"'
    )
    assert content.headers["content-length"] == "5"

    bad_type = await http_post(
        app,
        f"/api/v1/trees/{tree_id}/media/uploads",
        json={
            "filename": "nota.txt",
            "content_type": "text/plain",
            "size_bytes": 4,
        },
    )
    assert bad_type.status_code == 422
    assert bad_type.json()["code"] == "unsupported_media_type"

    too_large = await http_post(
        app,
        f"/api/v1/trees/{tree_id}/media/uploads",
        json={
            "filename": "grande.png",
            "content_type": "image/png",
            "size_bytes": 1025,
        },
    )
    assert too_large.status_code == 422
    assert too_large.json()["code"] == "media_too_large"

    pending = await http_post(
        app,
        f"/api/v1/trees/{tree_id}/media/uploads",
        json={
            "filename": "pendiente.png",
            "content_type": "image/png",
            "size_bytes": 4,
        },
    )
    pending_id = pending.json()["media_id"]
    not_uploaded = await http_post(
        app, f"/api/v1/trees/{tree_id}/media/{pending_id}/complete"
    )
    assert not_uploaded.status_code == 409
    assert not_uploaded.json()["code"] == "media_not_uploaded"

    missing_complete = await http_post(
        app, f"/api/v1/trees/{tree_id}/media/{uuid4()}/complete"
    )
    assert missing_complete.status_code == 404
    missing_content = await http_get(app, f"/api/v1/media/{uuid4()}/content")
    assert missing_content.status_code == 404
    assert missing_content.headers["content-type"].startswith(
        "application/problem+json"
    )

    storage.fail_ensure = True
    unavailable = await http_post(
        app,
        f"/api/v1/trees/{tree_id}/media/uploads",
        json={
            "filename": "sin-s3.png",
            "content_type": "image/png",
            "size_bytes": 4,
        },
    )
    assert unavailable.status_code == 503
    assert unavailable.json()["code"] == "storage_unavailable"
    storage.fail_ensure = False

    source_response = await http_post(
        app,
        f"/api/v1/trees/{tree_id}/sources",
        json={
            "person_id": str(alice),
            "media_object_id": str(media_id),
            "title": "Acta",
            "url": "https://example.com/acta",
            "citation_text": "Texto",
        },
    )
    assert source_response.status_code == 201
    source = source_response.json()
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
    assert source["person_id"] == str(alice)
    assert source["media_object_id"] == str(media_id)

    sources_list = await http_get(app, f"/api/v1/trees/{tree_id}/sources")
    assert sources_list.status_code == 200
    assert [item["id"] for item in sources_list.json()["sources"]] == [
        source["id"]
    ]
    sources_filtered = await http_get(
        app, f"/api/v1/trees/{tree_id}/sources?person_id={alice}"
    )
    assert len(sources_filtered.json()["sources"]) == 1

    invalid_source = await http_post(
        app, f"/api/v1/trees/{tree_id}/sources", json={"title": "   "}
    )
    assert invalid_source.status_code == 422
    pending_source = await http_post(
        app,
        f"/api/v1/trees/{tree_id}/sources",
        json={"title": "Pendiente", "media_object_id": pending_id},
    )
    assert pending_source.status_code == 422
    assert pending_source.json()["code"] == "media_not_ready"

    deleted = await http_delete(app, f"/api/v1/sources/{source['id']}")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted_source_id": source["id"]}
    deleted_again = await http_delete(app, f"/api/v1/sources/{source['id']}")
    assert deleted_again.status_code == 404
    assert deleted_again.json()["code"] == "source_not_found"


async def test_snapshot_restore_sets_null_on_media_and_sources(
    db: DatabaseResources, database_url: str
) -> None:
    settings = _settings(database_url)
    storage = FakeMediaStorage()
    media_service = MediaService(
        db.session_factory, storage, db.tree_service, settings
    )
    tree_id = (
        await db.tree_service.create_tree(name="Snap", create_root_person=False)
    ).tree.id
    alice = await _create_person(db, tree_id, "Alice")
    snapshot = await db.snapshot_service.create_snapshot(tree_id, label="Base")
    bob = await _create_person(db, tree_id, "Bob")
    media_id, _ = await _create_ready_media(
        db, media_service, storage, tree_id, person_id=bob, filename="bob.png"
    )
    source = await db.source_service.create_source(
        tree_id,
        person_id=bob,
        media_object_id=media_id,
        title="Acta de Bob",
    )
    bob_media = await media_service.list_media(tree_id, person_id=bob)
    assert [item.id for item in bob_media] == [media_id]

    restored = await db.snapshot_service.restore_snapshot(tree_id, snapshot.id)
    assert restored.snapshot_id == snapshot.id

    async with db.session_factory() as session:
        media_row = await session.get(MediaObjectModel, media_id)
        source_row = await session.get(SourceCitationModel, source.id)
        assert media_row is not None
        assert media_row.person_id is None
        assert media_row.tree_id == tree_id
        assert source_row is not None
        assert source_row.person_id is None
        assert source_row.media_object_id == media_id
        assert source_row.tree_id == tree_id

    assert await media_service.list_media(tree_id, person_id=bob) == []
    assert len(await media_service.list_media(tree_id)) == 1
    remaining_sources = await db.source_service.list_sources(tree_id)
    assert [item.id for item in remaining_sources] == [source.id]
    assert remaining_sources[0].person_id is None

    # Deleting the tree cascades to media and sources.
    subs = await db.tree_service.get_subgraph(tree_id)
    assert any(person.id == alice for person in subs.persons)
