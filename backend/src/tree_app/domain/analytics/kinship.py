"""Pure kinship calculator over the genealogical graph.

Semantics of the returned fields
--------------------------------
- ``description`` is oriented **from person A to person B**: it chains one
  natural Spanish sentence per graph step (``"Ana es madre de Beto; Beto es
  padre de Carla"``). Each sentence uses the gender of the person at the start
  of that step and names both endpoints.
- ``relationship`` is the short label of **person B with respect to person A**
  when the shortest path is a recognizable simple pattern (for example, if A
  is the parent of B and B is female, ``relationship`` is ``"hija"``; if A is
  the child of B and B is male, ``"padre"``). For compound paths that do not
  have a dedicated label the fallback is ``"familiar (N pasos)"``.
- ``degree`` is the number of links on the shortest path, or ``None`` for the
  same person or unrelated people.
- Paths are undirected and shortest; ties are broken deterministically by
  sorting the traversal start (smaller UUID string first), neighbor UUIDs and
  link ids, then re-orienting the result from A to B. This guarantees that
  swapping A and B yields the same ``related`` flag and ``degree`` and reverses
  both paths.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from tree_app.domain.entities.person import Person
from tree_app.domain.errors import NotFoundError
from tree_app.domain.value_objects.person_values import Gender

MAX_RELATIONSHIP_LENGTH = 120
MAX_DESCRIPTION_LENGTH = 300
PARENT_CHILD_KIND = "parent_child"
PARTNER_KIND = "partner"

SAME_PERSON_RELATIONSHIP = "misma persona"
SAME_PERSON_DESCRIPTION = "Es la misma persona"
UNRELATED_RELATIONSHIP = "sin parentesco"
UNRELATED_DESCRIPTION = "No se encontró parentesco en el árbol"


@dataclass(frozen=True, slots=True)
class KinshipLink:
    """A directed graph edge derived from a persisted relationship link.

    For ``parent_child`` links ``source_id`` is the parent and ``target_id``
    is the child. For ``partner`` links the pair is symmetric.
    """

    source_id: UUID
    target_id: UUID
    kind: str
    link_id: str


# Backwards/alternate name used in some call sites.
KinshipRelation = KinshipLink


@dataclass(slots=True)
class KinshipResult:
    """Result of a kinship query between two people."""

    related: bool
    relationship: str
    description: str
    degree: int | None
    path_person_ids: list[UUID]
    path_link_ids: list[str]


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _parent_word(gender: Gender) -> str:
    if gender is Gender.FEMALE:
        return "madre"
    if gender is Gender.MALE:
        return "padre"
    return "padre/madre"


def _child_word(gender: Gender) -> str:
    if gender is Gender.FEMALE:
        return "hija"
    if gender is Gender.MALE:
        return "hijo"
    return "hijo/a"


def _sibling_word(gender: Gender) -> str:
    if gender is Gender.FEMALE:
        return "hermana"
    if gender is Gender.MALE:
        return "hermano"
    return "hermano/a"


def _grandparent_word(gender: Gender) -> str:
    if gender is Gender.FEMALE:
        return "abuela"
    if gender is Gender.MALE:
        return "abuelo"
    return "abuelo/a"


def _grandchild_word(gender: Gender) -> str:
    if gender is Gender.FEMALE:
        return "nieta"
    if gender is Gender.MALE:
        return "nieto"
    return "nieto/a"


def _uncle_word(gender: Gender) -> str:
    if gender is Gender.FEMALE:
        return "tía"
    if gender is Gender.MALE:
        return "tío"
    return "tío/a"


def _niece_word(gender: Gender) -> str:
    if gender is Gender.FEMALE:
        return "sobrina"
    if gender is Gender.MALE:
        return "sobrino"
    return "sobrino/a"


def _cousin_word(gender: Gender) -> str:
    if gender is Gender.FEMALE:
        return "prima"
    if gender is Gender.MALE:
        return "primo"
    return "primo/a"


def _step_relation_word(direction: str, from_person: Person) -> str:
    if direction == "partner":
        return "pareja"
    if direction == "down":
        return _parent_word(from_person.gender)
    return _child_word(from_person.gender)


def _relationship_label(directions: Sequence[str], person_b: Person) -> str:
    if len(directions) > 4:
        return f"familiar ({len(directions)} pasos)"
    pattern = tuple(directions)
    gender = person_b.gender
    if pattern == ("down",):
        return _child_word(gender)
    if pattern == ("up",):
        return _parent_word(gender)
    if pattern == ("partner",):
        return "pareja"
    if pattern == ("up", "down"):
        return _sibling_word(gender)
    if pattern == ("up", "up"):
        return _grandparent_word(gender)
    if pattern == ("down", "down"):
        return _grandchild_word(gender)
    if pattern == ("up", "up", "down"):
        return _uncle_word(gender)
    if pattern in (("up", "down", "down"), ("down", "up")):
        return _niece_word(gender)
    if pattern == ("up", "up", "down", "down"):
        return _cousin_word(gender)
    return f"familiar ({len(pattern)} pasos)"


def _build_adjacency(
    links: Sequence[KinshipRelation],
) -> dict[UUID, list[KinshipLink]]:
    adjacency: dict[UUID, list[KinshipLink]] = {}
    for link in links:
        if (
            link.kind not in (PARENT_CHILD_KIND, PARTNER_KIND)
            or link.source_id == link.target_id
        ):
            continue
        adjacency.setdefault(link.source_id, []).append(link)
        adjacency.setdefault(link.target_id, []).append(link)
    for node, neighbors in adjacency.items():
        neighbors.sort(
            key=lambda link: (
                str(
                    link.target_id
                    if link.source_id == node
                    else link.source_id
                )
                + "\x00"
                + link.link_id
                + "\x00"
                + link.kind
            )
        )
    return adjacency


def _shortest_path(
    start: UUID,
    goal: UUID,
    adjacency: Mapping[UUID, list[KinshipLink]],
) -> tuple[list[UUID], list[KinshipLink]]:
    if start == goal:
        return [start], []
    queue: deque[UUID] = deque([start])
    parent_person: dict[UUID, UUID] = {start: start}
    parent_link: dict[UUID, KinshipLink] = {}
    while queue:
        current = queue.popleft()
        for link in adjacency.get(current, ()):
            neighbor = (
                link.target_id
                if link.source_id == current
                else link.source_id
            )
            if neighbor in parent_person:
                continue
            parent_person[neighbor] = current
            parent_link[neighbor] = link
            if neighbor == goal:
                person_path = [goal]
                link_path = []
                node = goal
                while node != start:
                    person_path.append(parent_person[node])
                    link_path.append(parent_link[node])
                    node = parent_person[node]
                person_path.reverse()
                link_path.reverse()
                return person_path, link_path
            queue.append(neighbor)
    return [], []


def _step_direction(link: KinshipLink, from_id: UUID, to_id: UUID) -> str:
    if link.kind == PARTNER_KIND:
        return "partner"
    if link.source_id == from_id and link.target_id == to_id:
        return "down"
    return "up"


def calculate_kinship(
    person_a_id: UUID,
    person_b_id: UUID,
    persons: Mapping[UUID, Person],
    links: Sequence[KinshipRelation],
) -> KinshipResult:
    """Calculate kinship and the shortest path between two people.

    Raises ``NotFoundError`` when either person is not present in ``persons``.
    """
    if person_a_id not in persons:
        raise NotFoundError("Person not found", code="person_not_found")
    if person_b_id not in persons:
        raise NotFoundError("Person not found", code="person_not_found")

    if person_a_id == person_b_id:
        return KinshipResult(
            related=True,
            relationship=SAME_PERSON_RELATIONSHIP,
            description=SAME_PERSON_DESCRIPTION,
            degree=None,
            path_person_ids=[person_a_id],
            path_link_ids=[],
        )

    adjacency = _build_adjacency(links)
    canonical_start, canonical_goal = (
        (person_a_id, person_b_id)
        if str(person_a_id) <= str(person_b_id)
        else (person_b_id, person_a_id)
    )
    path_person_ids, path_links = _shortest_path(
        canonical_start, canonical_goal, adjacency
    )
    if not path_person_ids:
        return KinshipResult(
            related=False,
            relationship=UNRELATED_RELATIONSHIP,
            description=UNRELATED_DESCRIPTION,
            degree=None,
            path_person_ids=[],
            path_link_ids=[],
        )

    if canonical_start != person_a_id:
        path_person_ids.reverse()
        path_links.reverse()

    directions: list[str] = []
    fragments: list[str] = []
    fragments_length = 0
    for index, link in enumerate(path_links):
        from_id = path_person_ids[index]
        to_id = path_person_ids[index + 1]
        direction = (
            "partner"
            if link.kind == PARTNER_KIND
            else ("down" if link.source_id == from_id else "up")
        )
        directions.append(direction)
        if fragments_length <= MAX_DESCRIPTION_LENGTH:
            from_person = persons[from_id]
            to_person = persons[to_id]
            fragment = (
                f"{from_person.display_name} es "
                f"{_step_relation_word(direction, from_person)} de "
                f"{to_person.display_name}"
            )
            fragments.append(fragment)
            fragments_length += len(fragment) + 2
    description_text = "; ".join(fragments)
    if len(fragments) < len(path_links) and (
        len(description_text) <= MAX_DESCRIPTION_LENGTH
    ):
        description_text += "; "
    description = _truncate(description_text, MAX_DESCRIPTION_LENGTH)
    relationship = _truncate(
        _relationship_label(directions, persons[person_b_id]),
        MAX_RELATIONSHIP_LENGTH,
    )
    return KinshipResult(
        related=True,
        relationship=relationship,
        description=description,
        degree=len(path_links),
        path_person_ids=path_person_ids,
        path_link_ids=[link.link_id for link in path_links],
    )
