"""Tree aggregate root entity."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from tree_app.domain._common import ensure_utc, utc_now
from tree_app.domain.errors import ValidationError

MAX_NAME_LENGTH = 200


def _validate_name(name: str) -> str:
    normalized = name.strip()
    if not normalized:
        raise ValidationError("Tree name must not be empty")
    if len(normalized) > MAX_NAME_LENGTH:
        raise ValidationError(
            f"Tree name must be at most {MAX_NAME_LENGTH} characters"
        )
    return normalized


@dataclass(slots=True)
class Tree:
    """A family tree container."""

    id: UUID
    name: str
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        self.name = _validate_name(self.name)
        self.created_at = ensure_utc(self.created_at)
        self.updated_at = ensure_utc(self.updated_at)

    @classmethod
    def create(
        cls,
        name: str,
        *,
        tree_id: UUID | None = None,
        now: datetime | None = None,
    ) -> Tree:
        """Build a new tree, generating an id and UTC timestamps if omitted."""
        timestamp = ensure_utc(now) if now is not None else utc_now()
        identifier = tree_id if tree_id is not None else uuid4()
        return cls(id=identifier, name=name, created_at=timestamp, updated_at=timestamp)

    def rename(self, name: str, now: datetime | None = None) -> None:
        """Validate and apply a new name, refreshing ``updated_at``."""
        validated = _validate_name(name)
        self.name = validated
        self.updated_at = ensure_utc(now) if now is not None else utc_now()
