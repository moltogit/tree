"""Media domain: uploaded media metadata, roles and filename sanitization."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from tree_app.domain._common import ensure_utc, utc_now
from tree_app.domain.errors import ValidationError

MAX_FILENAME_LENGTH = 300
MAX_CONTENT_TYPE_LENGTH = 120
MAX_STORAGE_KEY_LENGTH = 512


class MediaRole(StrEnum):
    """Intended use of a media object."""

    AVATAR = "avatar"
    DOCUMENT = "document"
    OTHER = "other"


class MediaStatus(StrEnum):
    """Lifecycle of a media object upload."""

    PENDING = "pending"
    READY = "ready"


def _validate_uuid(value: object, field: str) -> UUID:
    if not isinstance(value, UUID):
        raise ValidationError(f"Media {field} must be a UUID")
    return value


def _validate_optional_uuid(value: object, field: str) -> UUID | None:
    if value is None:
        return None
    return _validate_uuid(value, field)


def sanitize_filename(filename: str, *, max_length: int = MAX_FILENAME_LENGTH) -> str:
    """Return a safe basename, stripping path traversal and odd characters.

    The result is ASCII-only, contains no directory separators and is limited
    to ``max_length`` characters. Empty or traversal-only names are rejected.
    """
    if not isinstance(filename, str):
        raise ValidationError("Media filename must be a string", code="invalid_filename")
    raw = filename.strip()
    if not raw:
        raise ValidationError("Media filename must not be empty", code="invalid_filename")
    # Keep only the basename regardless of POSIX/Windows separators.
    basename = raw.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not basename or basename in {".", ".."}:
        raise ValidationError("Media filename must not be empty", code="invalid_filename")
    normalized = (
        unicodedata.normalize("NFKD", basename)
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    normalized = re.sub(r"[^A-Za-z0-9._ -]", "_", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip(" .")
    if not normalized or normalized in {".", ".."}:
        raise ValidationError(
            "Media filename must contain at least one safe character",
            code="invalid_filename",
        )
    if len(normalized) > max_length:
        raise ValidationError(
            f"Media filename must be at most {max_length} characters",
            code="invalid_filename",
        )
    return normalized


@dataclass(slots=True, kw_only=True)
class MediaObject:
    """Metadata of a file stored in S3-compatible object storage."""

    id: UUID
    tree_id: UUID
    person_id: UUID | None
    role: MediaRole
    filename: str
    content_type: str
    size_bytes: int
    storage_key: str
    status: MediaStatus = MediaStatus.PENDING
    created_at: datetime
    uploaded_at: datetime | None = None

    def __post_init__(self) -> None:
        self.id = _validate_uuid(self.id, "id")
        self.tree_id = _validate_uuid(self.tree_id, "tree_id")
        self.person_id = _validate_optional_uuid(self.person_id, "person_id")
        if not isinstance(self.role, MediaRole):
            try:
                self.role = MediaRole(self.role)
            except ValueError as exc:
                raise ValidationError(
                    f"Invalid media role: {self.role!r}", code="invalid_media_role"
                ) from exc
        if not isinstance(self.status, MediaStatus):
            raw_status = str(self.status)
            try:
                self.status = MediaStatus(raw_status)
            except ValueError as exc:
                raise ValidationError(
                    f"Invalid media status: {raw_status!r}",
                    code="invalid_media_status",
                ) from exc
        if not isinstance(self.filename, str):
            raise ValidationError("Media filename must be a string", code="invalid_filename")
        if (
            not self.filename
            or self.filename != self.filename.strip()
            or len(self.filename) > MAX_FILENAME_LENGTH
            or "/" in self.filename
            or "\\" in self.filename
            or self.filename in {".", ".."}
        ):
            raise ValidationError(
                "Media filename must be a safe basename of 1 to "
                f"{MAX_FILENAME_LENGTH} characters",
                code="invalid_filename",
            )
        if not isinstance(self.content_type, str):
            raise ValidationError("Media content_type must be a string")
        content_type = self.content_type.strip().lower()
        if not content_type or len(content_type) > MAX_CONTENT_TYPE_LENGTH:
            raise ValidationError(
                "Media content_type must be between 1 and "
                f"{MAX_CONTENT_TYPE_LENGTH} characters"
            )
        self.content_type = content_type
        if (
            not isinstance(self.size_bytes, int)
            or isinstance(self.size_bytes, bool)
            or self.size_bytes < 0
        ):
            raise ValidationError("Media size_bytes must be a non-negative integer")
        if not isinstance(self.storage_key, str) or not self.storage_key.strip():
            raise ValidationError("Media storage_key must not be empty")
        if len(self.storage_key) > MAX_STORAGE_KEY_LENGTH:
            raise ValidationError(
                f"Media storage_key must be at most {MAX_STORAGE_KEY_LENGTH} characters"
            )
        if not isinstance(self.created_at, datetime):
            raise ValidationError("Media created_at must be a datetime")
        self.created_at = ensure_utc(self.created_at)
        if self.uploaded_at is not None:
            if not isinstance(self.uploaded_at, datetime):
                raise ValidationError("Media uploaded_at must be a datetime or null")
            self.uploaded_at = ensure_utc(self.uploaded_at)

    @classmethod
    def create(
        cls,
        tree_id: UUID,
        *,
        role: MediaRole,
        filename: str,
        content_type: str,
        size_bytes: int,
        storage_key: str,
        person_id: UUID | None = None,
        now: datetime | None = None,
        media_id: UUID | None = None,
    ) -> MediaObject:
        """Build a pending media object with generated id and UTC timestamp."""
        if now is not None and not isinstance(now, datetime):
            raise ValidationError("Media timestamp must be a datetime")
        timestamp = ensure_utc(now) if now is not None else utc_now()
        identifier = media_id if media_id is not None else uuid4()
        return cls(
            id=identifier,
            tree_id=tree_id,
            person_id=person_id,
            role=role,
            filename=filename,
            content_type=content_type,
            size_bytes=size_bytes,
            storage_key=storage_key,
            status=MediaStatus.PENDING,
            created_at=timestamp,
            uploaded_at=None,
        )

    def content_url(self, api_prefix: str = "/api/v1") -> str:
        """Relative API URL that serves this media object's bytes."""
        return f"{api_prefix}/media/{self.id}/content"

    @property
    def is_ready(self) -> bool:
        """Whether the upload has been confirmed in storage."""
        return self.status is MediaStatus.READY


def default_role_for_content_type(content_type: str) -> MediaRole:
    """Infer a sensible default media role from the MIME type."""
    normalized = content_type.strip().lower()
    if normalized == "application/pdf":
        return MediaRole.DOCUMENT
    if normalized.startswith("image/"):
        return MediaRole.AVATAR
    return MediaRole.OTHER


def validate_media_content_type(
    content_type: str, *, allowed_types: list[str] | tuple[str, ...]
) -> str:
    """Validate and normalize a MIME type against the configured allow-list."""
    if not isinstance(content_type, str):
        raise ValidationError(
            "Media content_type must be a string", code="unsupported_media_type"
        )
    normalized = content_type.strip().lower()
    if not normalized or len(normalized) > MAX_CONTENT_TYPE_LENGTH:
        raise ValidationError(
            "Media content_type is invalid", code="unsupported_media_type"
        )
    allowed = {item.strip().lower() for item in allowed_types}
    if normalized not in allowed:
        raise ValidationError(
            f"Unsupported media type: {normalized}",
            code="unsupported_media_type",
        )
    return normalized


def validate_media_size(size_bytes: int, *, max_bytes: int) -> int:
    """Validate upload size constraints (positive and <= configured maximum)."""
    if not isinstance(size_bytes, int) or isinstance(size_bytes, bool) or size_bytes <= 0:
        raise ValidationError(
            "Media size_bytes must be greater than 0", code="invalid_media_size"
        )
    if size_bytes > max_bytes:
        raise ValidationError(
            f"Media file exceeds maximum allowed size of {max_bytes} bytes",
            code="media_too_large",
        )
    return size_bytes
