"""Transactional outbox port and graph event envelope (contracts/events)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID, uuid4


class GraphEventType(StrEnum):
    """Exact event types declared in contracts/events/graph-events.json."""

    PERSON_CREATED = "person.created"
    PERSON_UPDATED = "person.updated"
    PERSON_DELETED = "person.deleted"
    LINK_CREATED = "link.created"
    LINK_DELETED = "link.deleted"
    PERSONS_MERGED = "persons.merged"
    TREE_RESTORED = "tree.restored"
    GEDCOM_IMPORTED = "gedcom.imported"


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class GraphEvent:
    """Outbox event conforming to the GraphEventEnvelope JSON schema."""

    id: UUID
    tree_id: UUID
    type: GraphEventType
    occurred_at: datetime
    payload: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "occurred_at", _ensure_utc(self.occurred_at))

    @classmethod
    def create(
        cls,
        tree_id: UUID,
        event_type: GraphEventType,
        payload: dict[str, object] | None = None,
        *,
        occurred_at: datetime | None = None,
        event_id: UUID | None = None,
    ) -> GraphEvent:
        """Build a new event with a generated id and UTC timestamp."""
        timestamp = occurred_at if occurred_at is not None else datetime.now(UTC)
        identifier = event_id if event_id is not None else uuid4()
        return cls(
            id=identifier,
            tree_id=tree_id,
            type=event_type,
            occurred_at=_ensure_utc(timestamp),
            payload=dict(payload) if payload is not None else {},
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize to the JSON-compatible GraphEventEnvelope shape."""
        return {
            "id": str(self.id),
            "tree_id": str(self.tree_id),
            "type": self.type.value,
            "occurred_at": self.occurred_at.isoformat(),
            "payload": dict(self.payload),
        }


class OutboxRepository(Protocol):
    """Persistence operations for the transactional outbox."""

    async def append(self, event: GraphEvent) -> None: ...

    async def claim_pending(self, limit: int = 20) -> list[GraphEvent]: ...

    async def mark_processed(
        self, event_id: UUID, processed_at: datetime
    ) -> None: ...

    async def mark_failed(self, event_id: UUID, error: str) -> None: ...
