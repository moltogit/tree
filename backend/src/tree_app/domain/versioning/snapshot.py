"""Snapshot entity and restorable tree memento validation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from tree_app.domain._common import ensure_utc, utc_now
from tree_app.domain.entities.person import Person
from tree_app.domain.entities.union import Union
from tree_app.domain.errors import ValidationError

MAX_SNAPSHOT_TEXT_LENGTH = 200
MAX_UNION_PARTNERS = 2


def _normalize_optional_label(value: str | None, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError(f"Snapshot {field} must be a string or null")
    normalized = value.strip()
    if len(normalized) > MAX_SNAPSHOT_TEXT_LENGTH:
        raise ValidationError(
            f"Snapshot {field} must be at most {MAX_SNAPSHOT_TEXT_LENGTH} characters"
        )
    return normalized


def _validate_uuid(value: object, field: str) -> UUID:
    if not isinstance(value, UUID):
        raise ValidationError(f"Snapshot {field} must be a UUID")
    return value


def _validate_count(value: object, field: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValidationError(f"Snapshot {field} must be an integer")
    if value < 0:
        raise ValidationError(f"Snapshot {field} must be greater than or equal to 0")
    return value


@dataclass(slots=True, kw_only=True)
class Snapshot:
    """Immutable-style metadata of a persisted tree snapshot."""

    id: UUID
    tree_id: UUID
    label: str | None
    reason: str | None
    created_at: datetime
    person_count: int
    union_count: int

    def __post_init__(self) -> None:
        self.id = _validate_uuid(self.id, "id")
        self.tree_id = _validate_uuid(self.tree_id, "tree_id")
        self.label = _normalize_optional_label(self.label, "label")
        self.reason = _normalize_optional_label(self.reason, "reason")
        if not isinstance(self.created_at, datetime):
            raise ValidationError("Snapshot created_at must be a datetime")
        self.created_at = ensure_utc(self.created_at)
        self.person_count = _validate_count(self.person_count, "person_count")
        self.union_count = _validate_count(self.union_count, "union_count")

    @classmethod
    def create(
        cls,
        tree_id: UUID,
        *,
        label: str | None = None,
        reason: str | None = None,
        person_count: int = 0,
        union_count: int = 0,
        now: datetime | None = None,
        snapshot_id: UUID | None = None,
    ) -> Snapshot:
        """Build a validated snapshot with generated id and UTC timestamp."""
        timestamp = ensure_utc(now) if now is not None else utc_now()
        identifier = snapshot_id if snapshot_id is not None else uuid4()
        return cls(
            id=identifier,
            tree_id=tree_id,
            label=label,
            reason=reason,
            created_at=timestamp,
            person_count=person_count,
            union_count=union_count,
        )


@dataclass(slots=True, kw_only=True)
class TreeSnapshotPayload:
    """In-memory memento of a tree's active persons and unions.

    The entity serialization to/from JSON lives in the application layer; this
    domain value object only validates that a decoded memento is restorable.
    """

    tree_id: UUID
    persons: list[Person]
    unions: list[Union]

    def __post_init__(self) -> None:
        self.persons = list(self.persons)
        self.unions = list(self.unions)
        SnapshotRestoreSpecification.validate(self)

    @classmethod
    def from_entities(
        cls,
        tree_id: UUID,
        persons: list[Person],
        unions: list[Union],
    ) -> TreeSnapshotPayload:
        """Validate and wrap the active graph entities of a tree."""
        return cls(tree_id=tree_id, persons=list(persons), unions=list(unions))


class SnapshotRestoreSpecification:
    """Pure integrity rules for a restorable tree snapshot payload."""

    @staticmethod
    def validate(payload: TreeSnapshotPayload) -> None:
        """Raise ``ValidationError`` if the payload cannot be restored safely."""
        if not isinstance(payload.tree_id, UUID):
            raise ValidationError("Snapshot payload tree_id must be a UUID")
        person_ids: set[UUID] = set()
        for person in payload.persons:
            if not isinstance(person, Person):
                raise ValidationError("Snapshot payload persons must be Person entities")
            if not isinstance(person.id, UUID):
                raise ValidationError("Snapshot payload person id must be a UUID")
            if person.id in person_ids:
                raise ValidationError("Snapshot payload contains duplicate person ids")
            if person.tree_id != payload.tree_id:
                raise ValidationError(
                    "Snapshot payload contains a person from another tree"
                )
            person_ids.add(person.id)

        union_ids: set[UUID] = set()
        for union in payload.unions:
            if not isinstance(union, Union):
                raise ValidationError("Snapshot payload unions must be Union entities")
            if not isinstance(union.id, UUID):
                raise ValidationError("Snapshot payload union id must be a UUID")
            if union.id in union_ids:
                raise ValidationError("Snapshot payload contains duplicate union ids")
            if union.tree_id != payload.tree_id:
                raise ValidationError(
                    "Snapshot payload contains a union from another tree"
                )
            if len(union.partners) > MAX_UNION_PARTNERS:
                raise ValidationError("Snapshot union can have at most two partners")
            if len(set(union.partners)) != len(union.partners):
                raise ValidationError("Snapshot union partners must not contain duplicates")
            if len(set(union.children)) != len(union.children):
                raise ValidationError("Snapshot union children must not contain duplicates")
            if set(union.partners) & set(union.children):
                raise ValidationError(
                    "Snapshot union partners and children must be disjoint"
                )
            for member_id in (*union.partners, *union.children):
                if member_id not in person_ids:
                    raise ValidationError(
                        "Snapshot payload union references a missing person"
                    )
            union_ids.add(union.id)
