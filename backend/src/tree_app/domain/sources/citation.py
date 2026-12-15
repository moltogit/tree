"""Source citation domain entity (legal/document provenance attached to persons)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlparse
from uuid import UUID, uuid4

from tree_app.domain._common import ensure_utc, utc_now
from tree_app.domain.errors import ValidationError

MAX_SOURCE_TITLE_LENGTH = 300
MAX_SOURCE_URL_LENGTH = 2048
MAX_CITATION_TEXT_LENGTH = 5000


def _validate_uuid(value: object, field: str) -> UUID:
    if not isinstance(value, UUID):
        raise ValidationError(f"Source {field} must be a UUID")
    return value


def _validate_optional_uuid(value: object, field: str) -> UUID | None:
    if value is None:
        return None
    return _validate_uuid(value, field)


def _validate_title(title: str) -> str:
    if not isinstance(title, str):
        raise ValidationError("Source title must be a string")
    normalized = title.strip()
    if not normalized:
        raise ValidationError("Source title must not be empty")
    if len(normalized) > MAX_SOURCE_TITLE_LENGTH:
        raise ValidationError(
            f"Source title must be at most {MAX_SOURCE_TITLE_LENGTH} characters"
        )
    return normalized


def _validate_optional_url(url: str | None) -> str | None:
    if url is None:
        return None
    if not isinstance(url, str):
        raise ValidationError("Source url must be a string or null")
    normalized = url.strip()
    if not normalized:
        return None
    if len(normalized) > MAX_SOURCE_URL_LENGTH:
        raise ValidationError(
            f"Source url must be at most {MAX_SOURCE_URL_LENGTH} characters"
        )
    parsed = urlparse(normalized)
    if not parsed.scheme:
        raise ValidationError(
            "Source url must be an absolute URI", code="invalid_source_url"
        )
    return normalized


def _validate_optional_citation_text(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError("Source citation_text must be a string or null")
    normalized = value.strip()
    if len(normalized) > MAX_CITATION_TEXT_LENGTH:
        raise ValidationError(
            "Source citation_text must be at most "
            f"{MAX_CITATION_TEXT_LENGTH} characters"
        )
    return normalized or None


@dataclass(slots=True, kw_only=True)
class SourceCitation:
    """A documentary/legal source linked to a tree, person and/or media object."""

    id: UUID
    tree_id: UUID
    person_id: UUID | None
    media_object_id: UUID | None
    title: str
    url: str | None
    citation_text: str | None
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        self.id = _validate_uuid(self.id, "id")
        self.tree_id = _validate_uuid(self.tree_id, "tree_id")
        self.person_id = _validate_optional_uuid(self.person_id, "person_id")
        self.media_object_id = _validate_optional_uuid(
            self.media_object_id, "media_object_id"
        )
        self.title = _validate_title(self.title)
        self.url = _validate_optional_url(self.url)
        self.citation_text = _validate_optional_citation_text(self.citation_text)
        if not isinstance(self.created_at, datetime):
            raise ValidationError("Source created_at must be a datetime")
        if not isinstance(self.updated_at, datetime):
            raise ValidationError("Source updated_at must be a datetime")
        self.created_at = ensure_utc(self.created_at)
        self.updated_at = ensure_utc(self.updated_at)
        if self.updated_at < self.created_at:
            raise ValidationError("Source updated_at cannot precede created_at")

    @classmethod
    def create(
        cls,
        tree_id: UUID,
        *,
        title: str,
        person_id: UUID | None = None,
        media_object_id: UUID | None = None,
        url: str | None = None,
        citation_text: str | None = None,
        now: datetime | None = None,
        source_id: UUID | None = None,
    ) -> SourceCitation:
        """Build a validated citation with generated id and UTC timestamps."""
        if now is not None and not isinstance(now, datetime):
            raise ValidationError("Source timestamp must be a datetime")
        timestamp = ensure_utc(now) if now is not None else utc_now()
        identifier = source_id if source_id is not None else uuid4()
        return cls(
            id=identifier,
            tree_id=tree_id,
            person_id=person_id,
            media_object_id=media_object_id,
            title=title,
            url=url,
            citation_text=citation_text,
            created_at=timestamp,
            updated_at=timestamp,
        )
