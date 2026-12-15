"""Deterministic opaque link identifiers shared across the graph layer.

Formats (well under the 512 character API limit)::

    partner:<union_uuid>:<person_a_uuid>:<person_b_uuid>
    parent_child:<union_uuid>:<parent_uuid>:<child_uuid>

Partner UUIDs are ordered lexicographically so the id is stable regardless of
which person was supplied first. No escaping is ever needed because the fields
only contain ASCII alphanumerics, hyphens and colons.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from tree_app.domain.errors import ValidationError

MAX_LINK_ID_LENGTH = 512
PARTNER_KIND = "partner"
PARENT_CHILD_KIND = "parent_child"
LINK_KINDS = frozenset({PARTNER_KIND, PARENT_CHILD_KIND})


@dataclass(frozen=True, slots=True)
class ParsedLinkId:
    """Structured components encoded in an opaque link identifier."""

    kind: str
    union_id: UUID
    first_person_id: UUID
    second_person_id: UUID


def _ordered_pair(person_a: UUID, person_b: UUID) -> tuple[UUID, UUID]:
    if str(person_a) <= str(person_b):
        return person_a, person_b
    return person_b, person_a


def make_partner_link_id(union_id: UUID, person_a: UUID, person_b: UUID) -> str:
    """Build the canonical id for a partner link inside a union."""
    first, second = _ordered_pair(person_a, person_b)
    return f"{PARTNER_KIND}:{union_id}:{first}:{second}"


def make_parent_child_link_id(union_id: UUID, parent_id: UUID, child_id: UUID) -> str:
    """Build the canonical id for a parent -> child link inside a union."""
    return f"{PARENT_CHILD_KIND}:{union_id}:{parent_id}:{child_id}"


def parse_link_id(link_id: str) -> ParsedLinkId:
    """Parse a link id, raising ValidationError for malformed values."""
    if not link_id or len(link_id) > MAX_LINK_ID_LENGTH:
        raise ValidationError("Invalid link id")
    parts = link_id.split(":")
    if len(parts) != 4:
        raise ValidationError("Invalid link id")
    kind, union_text, first_text, second_text = parts
    if kind not in LINK_KINDS:
        raise ValidationError("Invalid link id kind")
    try:
        union_id = UUID(union_text)
        first_id = UUID(first_text)
        second_id = UUID(second_text)
    except ValueError as exc:
        raise ValidationError("Invalid link id") from exc
    if kind == PARTNER_KIND:
        first_id, second_id = _ordered_pair(first_id, second_id)
    return ParsedLinkId(
        kind=kind,
        union_id=union_id,
        first_person_id=first_id,
        second_person_id=second_id,
    )


def try_parse_link_id(link_id: str) -> ParsedLinkId | None:
    """Best-effort parse returning None for malformed identifiers."""
    try:
        return parse_link_id(link_id)
    except ValidationError:
        return None
