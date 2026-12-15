"""Pure planning of an atomic person merge.

``plan_person_merge`` never touches persistence: it receives the two domain
persons plus every union of the tree and returns the merged primary person, the
rewritten union list and the number of relocated/deduplicated memberships.
Application services use the same plan for ``dry_run`` previews and for the
real unit-of-work transaction, so both paths are guaranteed to agree.

Merge rules
-----------

* primary keeps its id, display name and creation timestamp;
* a field is taken from primary when present, otherwise from secondary;
* notes are concatenated with a blank line when both differ;
* every secondary membership is replaced by primary, deduplicated and removed
  from the opposite role (a person cannot be partner and child of one union);
* unions that become equivalent (same partner set) are coalesced, merging their
  children;
* unions without visible relations are dropped;
* the resulting parent->child graph must stay acyclic.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from tree_app.domain._common import ensure_utc, utc_now
from tree_app.domain.entities.person import Person
from tree_app.domain.entities.union import Union
from tree_app.domain.errors import ConflictError
from tree_app.domain.specifications.ancestry import AncestryCycleSpecification
from tree_app.domain.specifications.chronology import (
    ChronologicalCoherenceSpecification,
)
from tree_app.domain.value_objects.person_values import Gender


@dataclass(frozen=True, slots=True)
class MergePlan:
    """Immutable merge result ready to be persisted."""

    primary: Person
    unions: list[Union]
    moved_links: int


def _union_edges(unions: list[Union]) -> list[tuple[UUID, UUID]]:
    return [
        (parent_id, child_id)
        for union in unions
        for parent_id in union.partners
        for child_id in union.children
    ]


def _merged_notes(primary: Person, secondary: Person) -> str | None:
    if primary.notes is None:
        return secondary.notes
    if secondary.notes is None or primary.notes == secondary.notes:
        return primary.notes
    return f"{primary.notes}\n\n{secondary.notes}"


def _map_members(
    members: list[UUID], secondary_id: UUID, primary_id: UUID
) -> list[UUID]:
    mapped: list[UUID] = []
    for member in members:
        replacement = primary_id if member == secondary_id else member
        if replacement not in mapped:
            mapped.append(replacement)
    return mapped


def _union_has_visible_relations(union: Union) -> bool:
    if not union.partners and not union.children:
        return False
    return not (len(union.partners) == 1 and not union.children)


def _coalesce_equivalent_unions(
    unions: list[Union], now: datetime
) -> list[Union]:
    """Merge unions sharing the same partner set, unioning their children."""
    coalesced: list[Union] = []
    by_partners: dict[frozenset[UUID], Union] = {}
    for union in unions:
        if not union.partners:
            coalesced.append(union)
            continue
        key = frozenset(union.partners)
        existing = by_partners.get(key)
        if existing is None:
            by_partners[key] = union
            coalesced.append(union)
            continue
        children = list(existing.children)
        for child in union.children:
            if child not in children:
                children.append(child)
        if children == existing.children:
            continue
        merged = Union(
            id=existing.id,
            tree_id=existing.tree_id,
            partners=list(existing.partners),
            children=children,
            created_at=existing.created_at,
            updated_at=now,
        )
        position = coalesced.index(existing)
        coalesced[position] = merged
        by_partners[key] = merged
    return coalesced


def plan_person_merge(
    primary: Person,
    secondary: Person,
    unions: list[Union],
    *,
    now: datetime | None = None,
) -> MergePlan:
    """Compute the merged graph without mutating any input."""
    if primary.id == secondary.id:
        raise ConflictError(
            "Cannot merge a person with themselves", code="same_person"
        )
    if primary.tree_id != secondary.tree_id:
        raise ConflictError(
            "Cannot merge persons from different trees", code="tree_mismatch"
        )

    timestamp = ensure_utc(now) if now is not None else utc_now()
    merged_primary = Person(
        id=primary.id,
        tree_id=primary.tree_id,
        display_name=primary.display_name,
        gender=(
            primary.gender
            if primary.gender is not Gender.UNKNOWN
            else secondary.gender
        ),
        birth_date=(
            primary.birth_date
            if primary.birth_date is not None
            else secondary.birth_date
        ),
        death_date=(
            primary.death_date
            if primary.death_date is not None
            else secondary.death_date
        ),
        birth_place=(
            primary.birth_place
            if primary.birth_place is not None
            else secondary.birth_place
        ),
        death_place=(
            primary.death_place
            if primary.death_place is not None
            else secondary.death_place
        ),
        notes=_merged_notes(primary, secondary),
        position=(
            primary.position if primary.position is not None else secondary.position
        ),
        created_at=primary.created_at,
        updated_at=timestamp,
    )
    ChronologicalCoherenceSpecification.ensure_valid_person(merged_primary)

    rewritten: list[Union] = []
    moved_links = 0
    for union in sorted(unions, key=lambda item: (item.created_at, str(item.id))):
        if secondary.id in union.partners:
            moved_links += 1
        if secondary.id in union.children:
            moved_links += 1
        partners = _map_members(
            list(union.partners), secondary.id, primary.id
        )
        children = _map_members(
            list(union.children), secondary.id, primary.id
        )
        children = [child for child in children if child not in partners]
        changed = partners != union.partners or children != union.children
        rewritten.append(
            Union(
                id=union.id,
                tree_id=union.tree_id,
                partners=partners,
                children=children,
                created_at=union.created_at,
                updated_at=timestamp if changed else union.updated_at,
            )
        )

    coalesced = _coalesce_equivalent_unions(rewritten, timestamp)
    final_unions = [
        union for union in coalesced if _union_has_visible_relations(union)
    ]

    try:
        AncestryCycleSpecification.ensure_acyclic(_union_edges(final_unions))
    except ConflictError:
        raise
    except Exception as exc:
        raise ConflictError(
            "Merge would create an ancestry cycle", code="merge_cycle"
        ) from exc

    return MergePlan(
        primary=merged_primary, unions=final_unions, moved_links=moved_links
    )
