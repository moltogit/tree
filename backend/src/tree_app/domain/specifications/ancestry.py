"""Ancestry graph cycle detection specification."""

from collections import defaultdict
from collections.abc import Iterable
from uuid import UUID

from tree_app.domain.errors import AncestryCycleError, SelfRelationshipError


class AncestryCycleSpecification:
    """Pure rules for keeping the parent->child graph acyclic."""

    @staticmethod
    def find_cycle(edges: Iterable[tuple[UUID, UUID]]) -> list[UUID] | None:
        """Return the nodes participating in a cycle, or ``None`` when acyclic.

        Uses Kahn's topological sort: nodes that never reach in-degree zero are
        exactly the nodes involved in (or downstream of) a cycle. Self-edges
        therefore surface as a one-node "cycle".
        """
        adjacency: dict[UUID, set[UUID]] = defaultdict(set)
        in_degree: dict[UUID, int] = {}
        nodes: set[UUID] = set()
        for parent_id, child_id in edges:
            nodes.add(parent_id)
            nodes.add(child_id)
            if child_id not in adjacency[parent_id]:
                adjacency[parent_id].add(child_id)
                in_degree[child_id] = in_degree.get(child_id, 0) + 1
            in_degree.setdefault(parent_id, 0)

        queue = [node for node in nodes if in_degree.get(node, 0) == 0]
        visited = 0
        while queue:
            node = queue.pop()
            visited += 1
            for child in adjacency.get(node, set()):
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    queue.append(child)
        if visited == len(nodes):
            return None
        return sorted(
            (node for node in nodes if in_degree.get(node, 0) > 0), key=str
        )

    @classmethod
    def ensure_acyclic(cls, edges: Iterable[tuple[UUID, UUID]]) -> None:
        """Raise ``AncestryCycleError`` when the whole graph contains a cycle."""
        cycle = cls.find_cycle(edges)
        if cycle is not None:
            raise AncestryCycleError(
                "Graph contains an ancestry cycle involving "
                + ", ".join(str(node) for node in cycle)
            )

    @staticmethod
    def ancestors_of(edges: Iterable[tuple[UUID, UUID]], person_id: UUID) -> set[UUID]:
        """Return all transitive ancestors of ``person_id`` (excluding itself).

        Each edge is ``(parent_id, child_id)``. Cycles in the input are tolerated:
        the traversal tracks visited nodes and never returns ``person_id``.
        """
        parents_of: dict[UUID, set[UUID]] = defaultdict(set)
        for parent_id, child_id in edges:
            parents_of[child_id].add(parent_id)

        ancestors: set[UUID] = set()
        stack = list(parents_of.get(person_id, ()))
        while stack:
            current = stack.pop()
            if current == person_id or current in ancestors:
                continue
            ancestors.add(current)
            stack.extend(parents_of.get(current, ()))
        return ancestors

    @classmethod
    def is_satisfied_by(
        cls,
        edges: Iterable[tuple[UUID, UUID]],
        candidate_parent_id: UUID,
        candidate_child_id: UUID,
    ) -> bool:
        """Check whether adding parent->child keeps the graph acyclic.

        Self-relationships are rejected. Adding an edge that already exists is
        accepted idempotently. Otherwise the edge is rejected only if the
        candidate child is already an ancestor of the candidate parent.
        """
        if candidate_parent_id == candidate_child_id:
            return False
        ancestors = cls.ancestors_of(edges, candidate_parent_id)
        return candidate_child_id not in ancestors

    @classmethod
    def ensure_valid(
        cls,
        edges: Iterable[tuple[UUID, UUID]],
        candidate_parent_id: UUID,
        candidate_child_id: UUID,
    ) -> None:
        """Raise the specific domain error when the candidate edge is invalid."""
        if candidate_parent_id == candidate_child_id:
            raise SelfRelationshipError("A person cannot be their own parent")
        if not cls.is_satisfied_by(edges, candidate_parent_id, candidate_child_id):
            raise AncestryCycleError("Relation would create an ancestry cycle")
