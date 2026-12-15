"""Unit tests for ShareLink state and validation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from tree_app.domain import ShareLink, ShareRole, ValidationError

CREATED = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def _link(
    *,
    role: ShareRole = ShareRole.VIEWER,
    created_at: datetime = CREATED,
    expires_at: datetime | None = None,
    revoked_at: datetime | None = None,
    token: str = "token-value",
    redact_living: bool = True,
) -> ShareLink:
    return ShareLink(
        id=uuid4(),
        tree_id=uuid4(),
        token=token,
        role=role,
        redact_living=redact_living,
        created_at=created_at,
        expires_at=expires_at,
        revoked_at=revoked_at,
    )


def test_share_role_values() -> None:
    assert ShareRole.VIEWER.value == "viewer"
    assert ShareRole.EDITOR.value == "editor"


def test_active_link_without_expiry() -> None:
    link = _link()
    assert link.is_active(CREATED) is True
    assert link.is_active(CREATED + timedelta(days=1000)) is True
    assert link.can_write() is False


def test_editor_can_write_only_while_active() -> None:
    link = _link(role=ShareRole.EDITOR)
    assert link.can_write() is True

    revoked = _link(
        role=ShareRole.EDITOR,
        revoked_at=CREATED + timedelta(hours=1),
    )
    assert revoked.is_active() is False
    assert revoked.can_write() is False

    expired = _link(
        role=ShareRole.EDITOR,
        expires_at=CREATED + timedelta(days=1),
    )
    assert expired.is_active(CREATED + timedelta(hours=23)) is True
    assert expired.can_write(CREATED + timedelta(hours=23)) is True
    assert expired.is_active(CREATED + timedelta(days=1)) is False
    assert expired.can_write(CREATED + timedelta(days=1)) is False
    assert expired.is_active(CREATED + timedelta(days=2)) is False


def test_revoked_and_expired_interactions() -> None:
    expires_at = CREATED + timedelta(days=1)
    revoked_at = CREATED + timedelta(hours=2)
    link = _link(expires_at=expires_at, revoked_at=revoked_at)
    assert link.is_active(CREATED) is False
    assert link.is_active(CREATED + timedelta(days=2)) is False
    # Naive datetimes are treated as UTC for expiry checks.
    naive_after = datetime(2026, 1, 3, 12, 0)
    expiring = _link(expires_at=expires_at)
    assert expiring.is_active(naive_after) is False


def test_share_link_normalizes_timestamps() -> None:
    naive_created = datetime(2026, 1, 1, 12, 0)
    link = _link(
        created_at=naive_created,
        expires_at=CREATED + timedelta(days=5),
    )
    assert link.created_at.tzinfo is UTC
    assert link.expires_at is not None
    assert link.expires_at.tzinfo is UTC


def test_share_link_accepts_string_role() -> None:
    link = ShareLink(
        id=uuid4(),
        tree_id=uuid4(),
        token="tok",
        role="editor",  # type: ignore[arg-type]
        redact_living=False,
        created_at=CREATED,
    )
    assert link.role is ShareRole.EDITOR


@pytest.mark.parametrize("token", ["", "   ", " token", "token ", "x" * 129])
def test_share_link_rejects_invalid_tokens(token: str) -> None:
    with pytest.raises(ValidationError):
        _link(token=token)


def test_share_link_rejects_invalid_role_redaction_and_timestamps() -> None:
    with pytest.raises(ValidationError):
        ShareLink(
            id=uuid4(),
            tree_id=uuid4(),
            token="tok",
            role="owner",  # type: ignore[arg-type]
            redact_living=True,
            created_at=CREATED,
        )
    with pytest.raises(ValidationError):
        ShareLink(
            id=uuid4(),
            tree_id=uuid4(),
            token="tok",
            role=ShareRole.VIEWER,
            redact_living="yes",  # type: ignore[arg-type]
            created_at=CREATED,
        )
    with pytest.raises(ValidationError):
        _link(expires_at=CREATED)
    with pytest.raises(ValidationError):
        _link(revoked_at=CREATED - timedelta(seconds=1))
