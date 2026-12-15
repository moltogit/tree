"""Graph use cases: trees, persons, links, quick creation and undo."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from uuid import UUID, uuid4

from tree_app.application.dto import (
    CreateLinkResult,
    CreateTreeResult,
    DeleteLinkResult,
    DeletePersonResult,
    LinkView,
    MergeOutcome,
    QuickCreateResult,
    SubgraphView,
    UndoResult,
    UpdatePersonResult,
)
from tree_app.application.link_ids import (
    PARENT_CHILD_KIND,
    PARTNER_KIND,
    make_parent_child_link_id,
    make_partner_link_id,
    try_parse_link_id,
)
from tree_app.application.ports.graph import UndoRecord, UnitOfWork, UnitOfWorkFactory
from tree_app.application.ports.outbox import GraphEvent, GraphEventType
from tree_app.application.serialization import (
    person_from_payload,
    person_to_payload,
    union_list_from_payload,
    union_to_payload,
    uuid_list_from_payload,
)
from tree_app.domain.entities.person import Person
from tree_app.domain.entities.tree import Tree
from tree_app.domain.entities.union import Union
from tree_app.domain.errors import (
    ConflictError,
    NotFoundError,
    SelfRelationshipError,
    TreeMismatchError,
    ValidationError,
)
from tree_app.domain.resolution.merge import plan_person_merge
from tree_app.domain.specifications.ancestry import AncestryCycleSpecification
from tree_app.domain.specifications.chronology import ChronologicalCoherenceSpecification
from tree_app.domain.value_objects.fuzzy_date import FuzzyDate
from tree_app.domain.value_objects.person_values import Gender, Point

_ALLOWED_PATCH_FIELDS = frozenset(
    {
        "display_name",
        "gender",
        "birth_date",
        "death_date",
        "birth_place",
        "death_place",
        "notes",
        "position",
    }
)
_RELATION_KINDS = frozenset({"parent", "partner", "child"})
_LINK_KIND_PARENT = "parent_child"
_LINK_KIND_PARTNER = "partner"


def _uuid_strings(ids: Iterable[UUID]) -> list[str]:
    return [str(value) for value in sorted(set(ids), key=str)]


async def _emit_event(
    uow: UnitOfWork,
    tree_id: UUID,
    event_type: GraphEventType,
    payload: dict[str, object],
    occurred_at: datetime,
) -> None:
    """Append an outbox event inside the active transaction."""
    await uow.outbox.append(
        GraphEvent.create(
            tree_id,
            event_type,
            payload,
            occurred_at=occurred_at,
        )
    )


def _now() -> datetime:
    return datetime.now(UTC)


def _ordered_partner_pair(person_a: UUID, person_b: UUID) -> tuple[UUID, UUID]:
    if str(person_a) <= str(person_b):
        return person_a, person_b
    return person_b, person_a


def _union_recency_key(union: Union) -> tuple[datetime, datetime, str]:
    return (union.updated_at, union.created_at, str(union.id))


def _union_has_relations(union: Union) -> bool:
    """Whether the union still represents at least one visible link."""
    return len(union.partners) == 2 or (
        len(union.partners) >= 1 and len(union.children) >= 1
    )


def _edges_from_unions(unions: list[Union]) -> list[tuple[UUID, UUID]]:
    return [
        (parent_id, child_id)
        for union in unions
        for parent_id in union.partners
        for child_id in union.children
    ]


def _partner_link(
    tree_id: UUID, union_id: UUID, person_a: UUID, person_b: UUID
) -> LinkView:
    first, second = _ordered_partner_pair(person_a, person_b)
    return LinkView(
        id=make_partner_link_id(union_id, first, second),
        tree_id=tree_id,
        kind=PARTNER_KIND,
        source_person_id=first,
        target_person_id=second,
        union_id=union_id,
    )


def _parent_child_link(
    tree_id: UUID, union_id: UUID, parent_id: UUID, child_id: UUID
) -> LinkView:
    return LinkView(
        id=make_parent_child_link_id(union_id, parent_id, child_id),
        tree_id=tree_id,
        kind=PARENT_CHILD_KIND,
        source_person_id=parent_id,
        target_person_id=child_id,
        union_id=union_id,
    )


def _links_for_union_unsorted(union: Union) -> list[LinkView]:
    links: list[LinkView] = []
    if len(union.partners) == 2:
        links.append(
            _partner_link(
                union.tree_id, union.id, union.partners[0], union.partners[1]
            )
        )
    for parent_id in union.partners:
        for child_id in union.children:
            links.append(
                _parent_child_link(union.tree_id, union.id, parent_id, child_id)
            )
    return links


def _links_for_union(union: Union) -> list[LinkView]:
    return sorted(_links_for_union_unsorted(union), key=lambda link: link.id)


def _consume_payload_unions(payload: dict[str, object]) -> list[Union]:
    return union_list_from_payload(payload.get("prior_unions"))


def _payload_uuid(payload: dict[str, object], key: str) -> UUID:
    value = payload.get(key)
    if not isinstance(value, str):
        raise ValidationError(f"Undo payload field {key!r} is missing")
    try:
        return UUID(value)
    except ValueError as exc:
        raise ValidationError(f"Undo payload field {key!r} is invalid") from exc


def _coerce_gender(value: object) -> Gender:
    if isinstance(value, Gender):
        return value
    if isinstance(value, str):
        try:
            return Gender(value)
        except ValueError as exc:
            raise ValidationError(f"Invalid gender: {value!r}") from exc
    raise ValidationError("gender must be a valid Gender value")


def _coerce_optional_text(value: object, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a string or null")
    return value


def _coerce_optional_fuzzy_date(value: object, field: str) -> FuzzyDate | None:
    if value is None:
        return None
    if not isinstance(value, FuzzyDate):
        raise ValidationError(f"{field} must be a FuzzyDate or null")
    return value


def _coerce_optional_point(value: object) -> Point | None:
    if value is None:
        return None
    if not isinstance(value, Point):
        raise ValidationError("position must be a Point or null")
    return value


class TreeService:
    """Application service orchestrating the family graph use cases."""

    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    async def _require_tree(self, uow: UnitOfWork, tree_id: UUID) -> Tree:
        tree = await uow.trees.get(tree_id)
        if tree is None:
            raise NotFoundError("Tree not found")
        return tree

    async def list_trees(self) -> list[Tree]:
        async with self._uow_factory() as uow:
            return await uow.trees.list()

    async def create_tree(
        self, name: str = "Mi árbol", create_root_person: bool = True
    ) -> CreateTreeResult:
        now = _now()
        tree = Tree.create(name, now=now)
        async with self._uow_factory() as uow:
            await uow.trees.save(tree)
            root_person: Person | None = None
            if create_root_person:
                root_person = Person.create(tree.id, now=now)
                await uow.persons.save(root_person)
                await _emit_event(
                    uow,
                    tree.id,
                    GraphEventType.PERSON_CREATED,
                    {
                        "person_id": str(root_person.id),
                        "person_ids": [str(root_person.id)],
                    },
                    now,
                )
            await uow.commit()
        return CreateTreeResult(tree=tree, root_person=root_person)

    async def get_tree(self, tree_id: UUID) -> Tree:
        async with self._uow_factory() as uow:
            return await self._require_tree(uow, tree_id)

    async def update_tree(self, tree_id: UUID, name: str) -> Tree:
        async with self._uow_factory() as uow:
            tree = await self._require_tree(uow, tree_id)
            tree.rename(name, now=_now())
            await uow.trees.save(tree)
            await uow.commit()
            return tree

    async def get_subgraph(
        self,
        tree_id: UUID,
        root_person_id: UUID | None = None,
        depth: int = 12,
    ) -> SubgraphView:
        if depth < 1 or depth > 12:
            raise ValidationError("depth must be between 1 and 12")
        async with self._uow_factory() as uow:
            tree = await self._require_tree(uow, tree_id)
            all_persons = await uow.persons.list_by_tree(tree_id)
            if root_person_id is not None:
                root = await uow.persons.get(root_person_id)
                if root is None:
                    raise NotFoundError("Person not found")
                if root.tree_id != tree_id:
                    raise TreeMismatchError("Person does not belong to tree")
                neighbor_ids = await uow.persons.neighborhood_ids(
                    tree_id, root_person_id, depth
                )
                persons = [person for person in all_persons if person.id in neighbor_ids]
            else:
                persons = all_persons
            person_ids = {person.id for person in persons}
            all_unions = await uow.unions.list_by_tree(tree_id)
            unions = [
                union
                for union in all_unions
                if (union.partners or union.children)
                and all(member in person_ids for member in union.partners)
                and all(member in person_ids for member in union.children)
            ]
            links = sorted(
                (
                    link
                    for union in unions
                    for link in _links_for_union_unsorted(union)
                ),
                key=lambda link: link.id,
            )
            persons.sort(key=lambda person: str(person.id))
            unions.sort(key=lambda union: str(union.id))
            return SubgraphView(
                tree=tree, persons=persons, unions=unions, links=links
            )

    async def quick_create_person(
        self,
        tree_id: UUID,
        *,
        display_name: str | None = None,
        position: Point | None = None,
        relative_to_person_id: UUID | None = None,
        relation_kind: str | None = None,
    ) -> QuickCreateResult:
        """Create a person and optionally connect it to an existing relative.

        Rules:
        - No ``relative_to_person_id``: standalone person (no links or union).
        - ``parent``: if the relative is a child of a union with exactly one
          partner, the new person becomes that union's second partner;
          otherwise a new union ``partners=[new], children=[relative]`` is
          created.
        - ``partner``: if the relative is the single partner of a union, the
          new person is added as that union's second partner; otherwise a new
          union ``partners=[relative, new]`` is created (multiple marriages
          remain allowed).
        - ``child``: the most recent union where the relative is a partner
          receives the new child; if none exists, a new union
          ``partners=[relative], children=[new]`` is created.
        """
        async with self._uow_factory() as uow:
            await self._require_tree(uow, tree_id)
            relative: Person | None = None
            if relative_to_person_id is not None:
                if relation_kind is None:
                    raise ValidationError(
                        "relation_kind is required when relative_to_person_id is set"
                    )
                if relation_kind not in _RELATION_KINDS:
                    raise ValidationError(
                        "relation_kind must be one of parent, partner, child"
                    )
                relative = await uow.persons.get(relative_to_person_id)
                if relative is None:
                    raise NotFoundError("Relative person not found")
                if relative.tree_id != tree_id:
                    raise TreeMismatchError("Relative person does not belong to tree")
            elif relation_kind is not None and relation_kind not in _RELATION_KINDS:
                raise ValidationError(
                    "relation_kind must be one of parent, partner, child"
                )

            now = _now()
            person = Person.create(tree_id, display_name, position=position, now=now)
            result_union: Union | None = None
            prior_unions: list[dict[str, object]] = []
            created_union_ids: list[UUID] = []

            if relative is not None and relation_kind is not None:
                unions = await uow.unions.list_by_tree(tree_id)
                if relation_kind == "parent":
                    edges = _edges_from_unions(unions)
                    AncestryCycleSpecification.ensure_valid(
                        edges, person.id, relative.id
                    )
                    ChronologicalCoherenceSpecification.ensure_valid_filiation(
                        person, relative
                    )
                    candidates = [
                        union
                        for union in unions
                        if relative.id in union.children and len(union.partners) == 1
                    ]
                    if candidates:
                        target = max(candidates, key=_union_recency_key)
                        prior_unions.append(union_to_payload(target))
                        target.add_partner(person.id, now=now)
                        result_union = target
                    else:
                        target = Union.create(
                            tree_id,
                            partners=[person.id],
                            children=[relative.id],
                            now=now,
                        )
                        created_union_ids.append(target.id)
                        result_union = target
                elif relation_kind == "partner":
                    candidates = [
                        union
                        for union in unions
                        if relative.id in union.partners and len(union.partners) == 1
                    ]
                    if candidates:
                        target = max(candidates, key=_union_recency_key)
                        prior_unions.append(union_to_payload(target))
                        target.add_partner(person.id, now=now)
                        result_union = target
                    else:
                        target = Union.create(
                            tree_id,
                            partners=[relative.id, person.id],
                            now=now,
                        )
                        created_union_ids.append(target.id)
                        result_union = target
                else:
                    ChronologicalCoherenceSpecification.ensure_valid_filiation(
                        relative, person
                    )
                    candidates = [
                        union
                        for union in unions
                        if relative.id in union.partners
                    ]
                    if candidates:
                        target = max(candidates, key=_union_recency_key)
                        prior_unions.append(union_to_payload(target))
                        target.add_child(person.id, now=now)
                        result_union = target
                    else:
                        target = Union.create(
                            tree_id,
                            partners=[relative.id],
                            children=[person.id],
                            now=now,
                        )
                        created_union_ids.append(target.id)
                        result_union = target

            await uow.persons.save(person)
            if result_union is not None:
                await uow.unions.save(result_union)

            links: list[LinkView] = []
            if result_union is not None:
                links = sorted(
                    (
                        link
                        for link in _links_for_union(result_union)
                        if person.id in (link.source_person_id, link.target_person_id)
                    ),
                    key=lambda link: link.id,
                )
            affected_ids: set[UUID] = {person.id}
            if relative is not None:
                affected_ids.add(relative.id)
            if result_union is not None:
                affected_ids.update(result_union.partners)
                affected_ids.update(result_union.children)
            await _emit_event(
                uow,
                tree_id,
                GraphEventType.PERSON_CREATED,
                {
                    "person_id": str(person.id),
                    "person_ids": _uuid_strings(affected_ids),
                },
                now,
            )
            token = uuid4()
            await uow.undo.add(
                UndoRecord(
                    token=token,
                    tree_id=tree_id,
                    action="quick_create",
                    payload={
                        "person_id": str(person.id),
                        "created_union_ids": [
                            str(union_id) for union_id in created_union_ids
                        ],
                        "prior_unions": prior_unions,
                    },
                    created_at=now,
                )
            )
            await uow.commit()
            return QuickCreateResult(
                person=person,
                links=links,
                union=result_union,
                undo_token=str(token),
            )

    async def get_person(self, person_id: UUID) -> Person:
        async with self._uow_factory() as uow:
            person = await uow.persons.get(person_id)
            if person is None:
                raise NotFoundError("Person not found")
            return person

    async def update_person(
        self, person_id: UUID, changes: Mapping[str, object]
    ) -> UpdatePersonResult:
        unknown = set(changes) - _ALLOWED_PATCH_FIELDS
        if unknown:
            raise ValidationError(
                "Unknown person fields: " + ", ".join(sorted(unknown))
            )
        mapping: Mapping[str, object] = changes
        async with self._uow_factory() as uow:
            person = await uow.persons.get(person_id)
            if person is None:
                raise NotFoundError("Person not found")
            new_display_name = person.display_name
            new_gender = person.gender
            new_birth_date = person.birth_date
            new_death_date = person.death_date
            new_birth_place = person.birth_place
            new_death_place = person.death_place
            new_notes = person.notes
            new_position = person.position

            for key, value in mapping.items():
                if key == "display_name":
                    if not isinstance(value, str):
                        raise ValidationError("display_name must be a string")
                    new_display_name = value
                elif key == "gender":
                    new_gender = _coerce_gender(value)
                elif key == "birth_date":
                    new_birth_date = _coerce_optional_fuzzy_date(value, "birth_date")
                elif key == "death_date":
                    new_death_date = _coerce_optional_fuzzy_date(value, "death_date")
                elif key == "birth_place":
                    new_birth_place = _coerce_optional_text(value, "birth_place")
                elif key == "death_place":
                    new_death_place = _coerce_optional_text(value, "death_place")
                elif key == "notes":
                    new_notes = _coerce_optional_text(value, "notes")
                elif key == "position":
                    new_position = _coerce_optional_point(value)

            candidate = Person(
                id=person.id,
                tree_id=person.tree_id,
                display_name=new_display_name,
                gender=new_gender,
                birth_date=new_birth_date,
                death_date=new_death_date,
                birth_place=new_birth_place,
                death_place=new_death_place,
                notes=new_notes,
                position=new_position,
                created_at=person.created_at,
                updated_at=person.updated_at,
            )
            ChronologicalCoherenceSpecification.ensure_valid_person(candidate)
            now = _now()
            changed = candidate != person
            if changed:
                updated_person = Person(
                    id=person.id,
                    tree_id=person.tree_id,
                    display_name=candidate.display_name,
                    gender=candidate.gender,
                    birth_date=candidate.birth_date,
                    death_date=candidate.death_date,
                    birth_place=candidate.birth_place,
                    death_place=candidate.death_place,
                    notes=candidate.notes,
                    position=candidate.position,
                    created_at=person.created_at,
                    updated_at=now,
                )
                await uow.persons.save(updated_person)
            else:
                updated_person = person
            await _emit_event(
                uow,
                person.tree_id,
                GraphEventType.PERSON_UPDATED,
                {"person_id": str(person.id)},
                now,
            )
            token = uuid4()
            await uow.undo.add(
                UndoRecord(
                    token=token,
                    tree_id=person.tree_id,
                    action="update_person",
                    payload={"before": person_to_payload(person)},
                    created_at=now,
                )
            )
            await uow.commit()
            return UpdatePersonResult(person=updated_person, undo_token=str(token))

    async def delete_person(self, person_id: UUID) -> DeletePersonResult:
        async with self._uow_factory() as uow:
            person = await uow.persons.get(person_id)
            if person is None:
                raise NotFoundError("Person not found")
            now = _now()
            unions = await uow.unions.list_by_tree(person.tree_id)
            affected = [
                union
                for union in unions
                if person.id in union.partners or person.id in union.children
            ]
            prior_unions = [union_to_payload(union) for union in affected]
            affected_ids: set[UUID] = {person.id}
            for union in affected:
                affected_ids.update(union.partners)
                affected_ids.update(union.children)
            for union in affected:
                union.remove_partner(person.id, now=now)
                union.remove_child(person.id, now=now)
                if _union_has_relations(union):
                    await uow.unions.save(union)
                else:
                    await uow.unions.delete(union.id)
            await uow.persons.soft_delete(person.id, now)
            await _emit_event(
                uow,
                person.tree_id,
                GraphEventType.PERSON_DELETED,
                {
                    "person_id": str(person.id),
                    "person_ids": _uuid_strings(affected_ids),
                },
                now,
            )
            token = uuid4()
            await uow.undo.add(
                UndoRecord(
                    token=token,
                    tree_id=person.tree_id,
                    action="delete_person",
                    payload={
                        "person": person_to_payload(person),
                        "prior_unions": prior_unions,
                    },
                    created_at=now,
                )
            )
            await uow.commit()
            return DeletePersonResult(
                deleted_person_id=person.id, undo_token=str(token)
            )

    async def merge_persons(
        self,
        tree_id: UUID,
        primary_person_id: UUID,
        secondary_person_id: UUID,
    ) -> MergeOutcome:
        """Atomically merge ``secondary`` into ``primary`` and soft-delete it.

        The whole graph rewrite, outbox event and undo entry share one unit of
        work. Callers are responsible for creating a pre-merge snapshot.
        """
        async with self._uow_factory() as uow:
            await self._require_tree(uow, tree_id)
            if primary_person_id == secondary_person_id:
                raise ValidationError(
                    "Cannot merge a person with themselves", code="same_person"
                )
            primary = await uow.persons.get(primary_person_id)
            if primary is None:
                raise NotFoundError(
                    "Primary person not found", code="person_not_found"
                )
            secondary = await uow.persons.get(secondary_person_id)
            if secondary is None:
                raise NotFoundError(
                    "Secondary person not found", code="person_not_found"
                )
            if primary.tree_id != tree_id or secondary.tree_id != tree_id:
                raise TreeMismatchError("Persons must belong to the same tree")

            now = _now()
            unions = await uow.unions.list_by_tree(tree_id)
            plan = plan_person_merge(primary, secondary, unions, now=now)

            await uow.persons.save(plan.primary)
            planned_by_id = {union.id: union for union in plan.unions}
            for union in unions:
                planned = planned_by_id.get(union.id)
                if planned is None:
                    await uow.unions.delete(union.id)
                else:
                    await uow.unions.save(planned)
            await uow.persons.soft_delete(secondary.id, now)

            await _emit_event(
                uow,
                tree_id,
                GraphEventType.PERSONS_MERGED,
                {
                    "primary_person_id": str(primary.id),
                    "secondary_person_id": str(secondary.id),
                    "person_ids": [str(primary.id), str(secondary.id)],
                },
                now,
            )
            token = uuid4()
            await uow.undo.add(
                UndoRecord(
                    token=token,
                    tree_id=tree_id,
                    action="merge_persons",
                    payload={
                        "tree_id": str(tree_id),
                        "primary_before": person_to_payload(primary),
                        "secondary_before": {
                            **person_to_payload(secondary),
                            "is_deleted": False,
                            "deleted_at": None,
                        },
                        "prior_unions": [
                            union_to_payload(union) for union in unions
                        ],
                    },
                    created_at=now,
                )
            )
            await uow.commit()
        return MergeOutcome(
            primary_person=plan.primary,
            secondary_person_id=secondary.id,
            undo_token=str(token),
            moved_links=plan.moved_links,
        )

    async def create_link(
        self,
        tree_id: UUID,
        *,
        kind: str,
        person_id: UUID,
        other_person_id: UUID,
    ) -> CreateLinkResult:
        if kind not in (PARTNER_KIND, PARENT_CHILD_KIND):
            raise ValidationError("kind must be partner or parent_child")
        async with self._uow_factory() as uow:
            await self._require_tree(uow, tree_id)
            person = await uow.persons.get(person_id)
            if person is None:
                raise NotFoundError("Person not found")
            other = await uow.persons.get(other_person_id)
            if other is None:
                raise NotFoundError("Person not found")
            if person.tree_id != tree_id or other.tree_id != tree_id:
                raise TreeMismatchError("Persons must belong to the same tree")
            if person.id == other.id:
                raise SelfRelationshipError(
                    "A person cannot be linked to themself"
                )
            now = _now()
            unions = await uow.unions.list_by_tree(tree_id)
            prior_unions: list[dict[str, object]] = []
            created_union_ids: list[UUID] = []

            if kind == PARTNER_KIND:
                for union in unions:
                    if (
                        person.id in union.partners
                        and other.id in union.partners
                    ):
                        raise ConflictError("Persons are already partners")
                union = Union.create(
                    tree_id,
                    partners=[person.id, other.id],
                    now=now,
                )
                created_union_ids.append(union.id)
                await uow.unions.save(union)
                link = _partner_link(tree_id, union.id, person.id, other.id)
                result_union: Union | None = union
            else:
                for union in unions:
                    if (
                        person.id in union.partners
                        and other.id in union.children
                    ):
                        raise ConflictError("Parent-child relationship already exists")
                edges = _edges_from_unions(unions)
                AncestryCycleSpecification.ensure_valid(
                    edges, person.id, other.id
                )
                ChronologicalCoherenceSpecification.ensure_valid_filiation(
                    person, other
                )
                candidates = [
                    union
                    for union in unions
                    if person.id in union.partners
                    and other.id not in union.partners
                    and other.id not in union.children
                ]
                if candidates:
                    union = max(candidates, key=_union_recency_key)
                    prior_unions.append(union_to_payload(union))
                    union.add_child(other.id, now=now)
                    await uow.unions.save(union)
                else:
                    union = Union.create(
                        tree_id,
                        partners=[person.id],
                        children=[other.id],
                        now=now,
                    )
                    created_union_ids.append(union.id)
                    await uow.unions.save(union)
                link = _parent_child_link(tree_id, union.id, person.id, other.id)
                result_union = union

            affected_ids: set[UUID] = {person.id, other.id}
            if result_union is not None:
                affected_ids.update(result_union.partners)
                affected_ids.update(result_union.children)
            await _emit_event(
                uow,
                tree_id,
                GraphEventType.LINK_CREATED,
                {
                    "person_ids": _uuid_strings(affected_ids),
                    "link_id": link.id,
                },
                now,
            )
            token = uuid4()
            await uow.undo.add(
                UndoRecord(
                    token=token,
                    tree_id=tree_id,
                    action="create_link",
                    payload={
                        "created_union_ids": [
                            str(union_id) for union_id in created_union_ids
                        ],
                        "prior_unions": prior_unions,
                    },
                    created_at=now,
                )
            )
            await uow.commit()
            return CreateLinkResult(
                link=link, union=result_union, undo_token=str(token)
            )

    async def delete_link(self, tree_id: UUID, link_id: str) -> DeleteLinkResult:
        parsed = try_parse_link_id(link_id)
        if parsed is None:
            raise NotFoundError("Link not found")
        async with self._uow_factory() as uow:
            await self._require_tree(uow, tree_id)
            union = await uow.unions.get(parsed.union_id)
            if union is None or union.tree_id != tree_id:
                raise NotFoundError("Link not found")
            now = _now()
            prior_unions: list[dict[str, object]] = []
            created_union_ids: list[UUID] = []
            affected_ids: set[UUID] = {parsed.first_person_id, parsed.second_person_id}
            affected_ids.update(union.partners)
            affected_ids.update(union.children)

            if parsed.kind == PARTNER_KIND:
                first_id = parsed.first_person_id
                second_id = parsed.second_person_id
                if first_id == second_id or set(union.partners) != {
                    first_id,
                    second_id,
                }:
                    raise NotFoundError("Link not found")
                prior_unions.append(union_to_payload(union))
                children = list(union.children)
                if children:
                    union.remove_partner(second_id, now=now)
                    await uow.unions.save(union)
                    split = Union.create(
                        tree_id,
                        partners=[second_id],
                        children=children,
                        now=now,
                    )
                    await uow.unions.save(split)
                    created_union_ids.append(split.id)
                else:
                    await uow.unions.delete(union.id)
            else:
                parent_id = parsed.first_person_id
                child_id = parsed.second_person_id
                if (
                    parent_id not in union.partners
                    or child_id not in union.children
                ):
                    raise NotFoundError("Link not found")
                prior_unions.append(union_to_payload(union))
                other_partners = [
                    partner_id
                    for partner_id in union.partners
                    if partner_id != parent_id
                ]
                if not other_partners:
                    union.remove_child(child_id, now=now)
                    if _union_has_relations(union):
                        await uow.unions.save(union)
                    else:
                        await uow.unions.delete(union.id)
                else:
                    other_id = other_partners[0]
                    union.remove_child(child_id, now=now)
                    await uow.unions.save(union)
                    split = Union.create(
                        tree_id,
                        partners=[other_id],
                        children=[child_id],
                        now=now,
                    )
                    await uow.unions.save(split)
                    created_union_ids.append(split.id)

            await _emit_event(
                uow,
                tree_id,
                GraphEventType.LINK_DELETED,
                {
                    "person_ids": _uuid_strings(affected_ids),
                    "link_id": link_id,
                },
                now,
            )
            token = uuid4()
            await uow.undo.add(
                UndoRecord(
                    token=token,
                    tree_id=tree_id,
                    action="delete_link",
                    payload={
                        "created_union_ids": [
                            str(union_id) for union_id in created_union_ids
                        ],
                        "prior_unions": prior_unions,
                    },
                    created_at=now,
                )
            )
            await uow.commit()
            return DeleteLinkResult(deleted_link_id=link_id, undo_token=str(token))

    async def undo(self, tree_id: UUID, undo_token: str) -> UndoResult:
        """Revert a tokenized action and emit its corresponding outbox event.

        Event mapping: ``quick_create`` -> ``person.deleted`` (new person plus
        affected union members); ``update_person`` -> ``person.updated``;
        ``delete_person`` -> ``person.created`` (restored person plus affected
        members); ``create_link`` -> ``link.deleted``; ``delete_link`` ->
        ``link.created``; ``merge_persons`` -> ``person.updated`` for the
        primary plus ``person.created`` for the restored secondary (both list
        all affected union members in ``person_ids``).
        """
        try:
            token = UUID(undo_token)
        except ValueError as exc:
            raise NotFoundError("Undo token not found") from exc
        async with self._uow_factory() as uow:
            entry = await uow.undo.get(token)
            if entry is None:
                raise NotFoundError("Undo token not found")
            if entry.tree_id != tree_id:
                raise TreeMismatchError("Undo token belongs to another tree")
            if entry.consumed_at is not None:
                raise ConflictError(
                    "Undo token has already been consumed", code="undo_consumed"
                )
            now = _now()
            if entry.expires_at is not None and entry.expires_at <= now:
                raise ConflictError("Undo token has expired", code="undo_expired")

            payload = entry.payload
            if entry.action == "quick_create":
                person_id = _payload_uuid(payload, "person_id")
                created_ids = uuid_list_from_payload(payload.get("created_union_ids"))
                prior = _consume_payload_unions(payload)
                affected_ids = {person_id}
                for union_id in created_ids:
                    created_union = await uow.unions.get(union_id)
                    if created_union is not None:
                        affected_ids.update(created_union.partners)
                        affected_ids.update(created_union.children)
                    await uow.unions.delete(union_id)
                for union in prior:
                    affected_ids.update(union.partners)
                    affected_ids.update(union.children)
                    await uow.unions.save(union)
                await uow.persons.delete_permanently(person_id)
                await _emit_event(
                    uow,
                    tree_id,
                    GraphEventType.PERSON_DELETED,
                    {
                        "person_id": str(person_id),
                        "person_ids": _uuid_strings(affected_ids),
                    },
                    now,
                )
            elif entry.action == "update_person":
                previous = person_from_payload(payload.get("before"))
                await uow.persons.restore(previous)
                await _emit_event(
                    uow,
                    tree_id,
                    GraphEventType.PERSON_UPDATED,
                    {"person_id": str(previous.id)},
                    now,
                )
            elif entry.action == "delete_person":
                previous_person = person_from_payload(payload.get("person"))
                prior = _consume_payload_unions(payload)
                affected_ids = {previous_person.id}
                for union in prior:
                    affected_ids.update(union.partners)
                    affected_ids.update(union.children)
                await uow.persons.restore(previous_person)
                for union in prior:
                    await uow.unions.save(union)
                await _emit_event(
                    uow,
                    tree_id,
                    GraphEventType.PERSON_CREATED,
                    {
                        "person_id": str(previous_person.id),
                        "person_ids": _uuid_strings(affected_ids),
                    },
                    now,
                )
            elif entry.action == "merge_persons":
                primary_before = person_from_payload(payload.get("primary_before"))
                secondary_before = person_from_payload(
                    payload.get("secondary_before")
                )
                prior = _consume_payload_unions(payload)
                current = await uow.unions.list_by_tree(tree_id)
                affected_ids = {primary_before.id, secondary_before.id}
                for union in current:
                    affected_ids.update(union.partners)
                    affected_ids.update(union.children)
                for union in prior:
                    affected_ids.update(union.partners)
                    affected_ids.update(union.children)
                prior_ids = {union.id for union in prior}
                for union in current:
                    if union.id not in prior_ids:
                        await uow.unions.delete(union.id)
                for union in prior:
                    await uow.unions.save(union)
                await uow.persons.restore(primary_before)
                await uow.persons.restore(secondary_before)
                # Reindex the merged primary and every affected relative, then
                # recreate the secondary's RAG document.
                await _emit_event(
                    uow,
                    tree_id,
                    GraphEventType.PERSON_UPDATED,
                    {
                        "person_id": str(primary_before.id),
                        "person_ids": _uuid_strings(affected_ids),
                    },
                    now,
                )
                await _emit_event(
                    uow,
                    tree_id,
                    GraphEventType.PERSON_CREATED,
                    {
                        "person_id": str(secondary_before.id),
                        "person_ids": _uuid_strings(affected_ids),
                    },
                    now,
                )
            elif entry.action in ("create_link", "delete_link"):
                created_ids = uuid_list_from_payload(payload.get("created_union_ids"))
                prior = _consume_payload_unions(payload)
                link_affected_ids: set[UUID] = set()
                for union_id in created_ids:
                    created_union = await uow.unions.get(union_id)
                    if created_union is not None:
                        link_affected_ids.update(created_union.partners)
                        link_affected_ids.update(created_union.children)
                    await uow.unions.delete(union_id)
                for union in prior:
                    link_affected_ids.update(union.partners)
                    link_affected_ids.update(union.children)
                    await uow.unions.save(union)
                undo_event_type = (
                    GraphEventType.LINK_CREATED
                    if entry.action == "delete_link"
                    else GraphEventType.LINK_DELETED
                )
                await _emit_event(
                    uow,
                    tree_id,
                    undo_event_type,
                    {
                        "person_ids": _uuid_strings(link_affected_ids),
                        "link_id": None,
                    },
                    now,
                )
            else:
                raise ValidationError(f"Unknown undo action: {entry.action}")

            await uow.undo.mark_consumed(token, now)
            await uow.commit()
            return UndoResult(undone=True, action=entry.action, tree_id=entry.tree_id)
