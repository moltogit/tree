"""Share-link entity and role value object."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from tree_app.domain._common import ensure_utc, utc_now
from tree_app.domain.errors import ValidationError

MAX_TOKEN_LENGTH = 128


class ShareRole(StrEnum):
    """Capabilities granted by a share link."""

    VIEWER = "viewer"
    EDITOR = "editor"


@dataclass(slots=True)
class ShareLink:
    """A revocable, optionally expiring capability link for a tree."""

    id: UUID
    tree_id: UUID
    token: str
    role: ShareRole
    redact_living: bool
    created_at: datetime
    expires_at: datetime | None = None
    revoked_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.token, str):
            raise ValidationError("Share token must be a string")
        token = self.token.strip()
        if not token:
            raise ValidationError("Share token must not be empty")
        if token != self.token:
            raise ValidationError("Share token must not contain surrounding whitespace")
        if len(self.token) > MAX_TOKEN_LENGTH:
            raise ValidationError(
                f"Share token must be at most {MAX_TOKEN_LENGTH} characters"
            )
        if not isinstance(self.role, ShareRole):
            try:
                self.role = ShareRole(self.role)
            except ValueError as exc:
                raise ValidationError(f"Invalid share role: {self.role!r}") from exc
        if not isinstance(self.redact_living, bool):
            raise ValidationError("redact_living must be a boolean")
        self.created_at = ensure_utc(self.created_at)
        if self.expires_at is not None:
            self.expires_at = ensure_utc(self.expires_at)
            if self.expires_at <= self.created_at:
                raise ValidationError("Share expiration must be after creation")
        if self.revoked_at is not None:
            self.revoked_at = ensure_utc(self.revoked_at)
            if self.revoked_at < self.created_at:
                raise ValidationError("Share revocation cannot precede creation")

    def is_active(self, now: datetime | None = None) -> bool:
        """Whether the link is neither revoked nor expired at ``now``."""
        if self.revoked_at is not None:
            return False
        if self.expires_at is not None:
            reference = ensure_utc(now) if now is not None else utc_now()
            if self.expires_at <= reference:
                return False
        return True

    def can_write(self, now: datetime | None = None) -> bool:
        """Whether this link grants editor (write) capabilities at ``now``."""
        return self.is_active(now) and self.role is ShareRole.EDITOR
