"""Unit tests for media domain entities, roles and validation helpers."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from tree_app.domain import MediaObject, MediaRole, MediaStatus, ValidationError
from tree_app.domain.sources import (
    default_role_for_content_type,
    sanitize_filename,
    validate_media_content_type,
    validate_media_size,
)

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def test_media_role_values() -> None:
    assert [role.value for role in MediaRole] == ["avatar", "document", "other"]
    assert MediaRole("avatar") is MediaRole.AVATAR


def test_sanitize_filename_strips_paths_and_weird_characters() -> None:
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("C:\\Users\\ana\\foto.png") == "foto.png"
    assert sanitize_filename("/tmp/acta final.pdf") == "acta final.pdf"
    assert sanitize_filename("ñandú acta.pdf") == "nandu acta.pdf"
    weird = sanitize_filename('foto<>:"|?*name.png')
    assert "/" not in weird and "\\" not in weird
    assert weird.endswith(".png")
    assert all(ch.isalnum() or ch in "._ -" for ch in weird)
    assert sanitize_filename("  ..hidden..  ") == "hidden"


@pytest.mark.parametrize(
    "candidate",
    ["", "   ", "/", "...", "..", "foo/..", "a" * 301],
)
def test_sanitize_filename_rejects_empty_and_too_long(candidate: str) -> None:
    with pytest.raises(ValidationError) as exc_info:
        sanitize_filename(candidate)
    assert exc_info.value.code == "invalid_filename"


def test_media_object_create_and_content_url() -> None:
    tree_id = uuid4()
    person_id = uuid4()
    media = MediaObject.create(
        tree_id,
        person_id=person_id,
        role=MediaRole.AVATAR,
        filename="foto.png",
        content_type="IMAGE/PNG",
        size_bytes=123,
        storage_key="trees/x/media/y/foto.png",
        now=NOW,
        media_id=uuid4(),
    )
    assert media.status is MediaStatus.PENDING
    assert media.is_ready is False
    assert media.content_type == "image/png"
    assert media.uploaded_at is None
    assert media.created_at == NOW
    assert media.content_url() == f"/api/v1/media/{media.id}/content"
    assert media.content_url("/v2") == f"/v2/media/{media.id}/content"


def test_media_object_accepts_status_strings_and_ready_flag() -> None:
    media_id = uuid4()
    media = MediaObject(
        id=media_id,
        tree_id=uuid4(),
        person_id=None,
        role="document",
        filename="acta.pdf",
        content_type="application/pdf",
        size_bytes=0,
        storage_key="trees/x/media/y/acta.pdf",
        status="ready",
        created_at=NOW,
        uploaded_at=NOW,
    )
    assert media.role is MediaRole.DOCUMENT
    assert media.status is MediaStatus.READY
    assert media.is_ready is True


@pytest.mark.parametrize(
    "overrides",
    [
        {"role": "invalid"},
        {"status": "uploaded"},
        {"filename": ""},
        {"filename": "../evil.png"},
        {"filename": "a" * 301},
        {"content_type": "  "},
        {"content_type": "x" * 121},
        {"size_bytes": -1},
        {"size_bytes": True},
        {"storage_key": ""},
        {"storage_key": "k" * 513},
        {"person_id": "not-a-uuid"},
        {"tree_id": "not-a-uuid"},
        {"uploaded_at": "not-a-date"},
    ],
)
def test_media_object_validation_rejects_bad_values(
    overrides: dict[str, object],
) -> None:
    values: dict[str, object] = {
        "id": uuid4(),
        "tree_id": uuid4(),
        "person_id": None,
        "role": MediaRole.AVATAR,
        "filename": "foto.png",
        "content_type": "image/png",
        "size_bytes": 10,
        "storage_key": "trees/x/media/y/foto.png",
        "status": "pending",
        "created_at": NOW,
        "uploaded_at": None,
    }
    values.update(overrides)
    with pytest.raises(ValidationError):
        MediaObject(**values)  # type: ignore[arg-type]


def test_default_role_for_content_type() -> None:
    assert default_role_for_content_type("application/pdf") is MediaRole.DOCUMENT
    assert default_role_for_content_type("image/png") is MediaRole.AVATAR
    assert default_role_for_content_type(" text/plain ") is MediaRole.OTHER


def test_validate_media_content_type() -> None:
    allowed = ["image/png", "application/pdf"]
    assert validate_media_content_type(" IMAGE/PNG ", allowed_types=allowed) == "image/png"
    with pytest.raises(ValidationError) as exc_info:
        validate_media_content_type("text/plain", allowed_types=allowed)
    assert exc_info.value.code == "unsupported_media_type"
    with pytest.raises(ValidationError) as empty:
        validate_media_content_type("", allowed_types=allowed)
    assert empty.value.code == "unsupported_media_type"


def test_validate_media_size() -> None:
    assert validate_media_size(10, max_bytes=10) == 10
    with pytest.raises(ValidationError) as too_large:
        validate_media_size(11, max_bytes=10)
    assert too_large.value.code == "media_too_large"
    with pytest.raises(ValidationError) as zero:
        validate_media_size(0, max_bytes=10)
    assert zero.value.code == "invalid_media_size"
    with pytest.raises(ValidationError) as flag:
        validate_media_size(True, max_bytes=10)
    assert flag.value.code == "invalid_media_size"
