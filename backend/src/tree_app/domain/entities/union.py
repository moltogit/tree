"""Union entity representing a partnership and its children."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from tree_app.domain._common import ensure_utc, utc_now
from tree_app.domain.errors import ValidationError

MAX_PARTNERS = 2


@dataclass(slots=True)
class Union:
    """A union of up to two partners and any number of children.

    Cross-entity tree ownership of person ids is enforced by application
    services; this entity validates the internal set invariants and UUID shape.
    """

    id: UUID
    tree_id: UUID
    partners: list[UUID]
    children: list[UUID]
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        self.partners = list(self.partners)
        self.children = list(self.children)
        self._validate_members()
        self.created_at = ensure_utc(self.created_at)
        self.updated_at = ensure_utc(self.updated_at)

    def _validate_members(self) -> None:
        if not isinstance(self.tree_id, UUID):
            raise ValidationError("Union tree_id must be a UUID")
        if len(self.partners) > MAX_PARTNERS:
            raise ValidationError("A union can have at most two partners")
        if len(set(self.partners)) != len(self.partners):
            raise ValidationError("Union partners must not contain duplicates")
        if len(set(self.children)) != len(self.children):
            raise ValidationError("Union children must not contain duplicates")
        if set(self.partners) & set(self.children):
            raise ValidationError("Union partners and children must be disjoint")

    def _touch(self, now: datetime | None) -> None:
        self.updated_at = ensure_utc(now) if now is not None else utc_now()

    @classmethod
    def create(
        cls,
        tree_id: UUID,
        partners: Iterable[UUID] = (),
        children: Iterable[UUID] = (),
        *,
        now: datetime | None = None,
        union_id: UUID | None = None,
    ) -> Union:
        """Build a validated union with UTC timestamps."""
        timestamp = ensure_utc(now) if now is not None else utc_now()
        identifier = union_id if union_id is not None else uuid4()
        return cls(
            id=identifier,
            tree_id=tree_id,
            partners=list(partners),
            children=list(children),
            created_at=timestamp,
            updated_at=timestamp,
        )

    def add_partner(self, person_id: UUID, now: datetime | None = None) -> None:
        """Add a partner, enforcing uniqueness, disjointness and max two."""
        if person_id in self.partners:
            raise ValidationError("Person is already a partner of this union")
        if person_id in self.children:
            raise ValidationError("A child cannot also be a partner of the same union")
        if len(self.partners) >= MAX_PARTNERS:
            raise ValidationError("A union can have at most two partners")
        self.partners.append(person_id)
        self._touch(now)

    def remove_partner(self, person_id: UUID, now: datetime | None = None) -> bool:
        """Remove a partner if present, returning whether it was removed."""
        if person_id not in self.partners:
            return False
        self.partners.remove(person_id)
        self._touch(now)
        return True

    def add_child(self, person_id: UUID, now: datetime | None = None) -> None:
        """Add a child, enforcing uniqueness and disjointness with partners."""
        if person_id in self.children:
            raise ValidationError("Person is already a child of this union")
        if person_id in self.partners:
            raise ValidationError("A partner cannot also be a child of the same union")
        self.children.append(person_id)
        self._touch(now)

    def remove_child(self, person_id: UUID, now: datetime | None = None) -> bool:
        """Remove a child if present, returning whether it was removed."""
        if person_id not in self.children:
            return False
        self.children.remove(person_id)
        self._touch(now)
        return True
