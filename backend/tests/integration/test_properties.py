from __future__ import annotations

import asyncio
import contextlib
from collections import defaultdict

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tree_app.domain import AncestryCycleError, ConflictError, SelfRelationshipError
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.wiring import build_database_resources


def _is_acyclic(edges: list[tuple[object, object]]) -> bool:
    adjacency: dict[object, list[object]] = defaultdict(list)
    for parent, child in edges:
        adjacency[parent].append(child)
    visiting: set[object] = set()
    visited: set[object] = set()

    def visit(node: object) -> bool:
        if node in visiting:
            return False
        if node in visited:
            return True
        visiting.add(node)
        for nxt in adjacency[node]:
            if not visit(nxt):
                return False
        visiting.remove(node)
        visited.add(node)
        return True

    return all(visit(node) for node in list(adjacency))


async def _run_link_scenario(database_url: str, ops: list[tuple[int, int]]) -> bool:
    resources = build_database_resources(
        Settings(env="test", database_url=database_url, database_pool_size=2)
    )
    try:
        svc = resources.tree_service
        tree_id = (await svc.create_tree(create_root_person=False)).tree.id
        people = [
            (await svc.quick_create_person(tree_id, display_name=f"P{i}")).person
            for i in range(4)
        ]
        ids = [person.id for person in people]
        for parent_idx, child_idx in ops:
            with contextlib.suppress(
                SelfRelationshipError, AncestryCycleError, ConflictError
            ):
                await svc.create_link(
                    tree_id,
                    kind="parent_child",
                    person_id=ids[parent_idx],
                    other_person_id=ids[child_idx],
                )
        subgraph = await svc.get_subgraph(tree_id)
        edges = [
            (link.source_person_id, link.target_person_id)
            for link in subgraph.links
            if link.kind == "parent_child"
        ]
        return _is_acyclic(edges)
    finally:
        await resources.dispose()


@settings(
    max_examples=12,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(st.lists(st.tuples(st.integers(0, 3), st.integers(0, 3)), max_size=8))
def test_parent_child_links_always_keep_graph_acyclic(
    database_url: str, ops: list[tuple[int, int]]
) -> None:
    assert asyncio.run(_run_link_scenario(database_url, ops)) is True


async def _run_quick_create_scenario(
    database_url: str, ops: list[tuple[int, str]]
) -> bool:
    resources = build_database_resources(
        Settings(env="test", database_url=database_url, database_pool_size=2)
    )
    try:
        svc = resources.tree_service
        tree_id = (await svc.create_tree(create_root_person=False)).tree.id
        seeds = [
            (await svc.quick_create_person(tree_id, display_name=f"Seed{i}")).person
            for i in range(2)
        ]
        for relative_idx, relation_kind in ops:
            relative = seeds[relative_idx]
            await svc.quick_create_person(
                tree_id,
                display_name="Nueva",
                relative_to_person_id=relative.id,
                relation_kind=relation_kind,
            )
        subgraph = await svc.get_subgraph(tree_id)
        edges = [
            (link.source_person_id, link.target_person_id)
            for link in subgraph.links
            if link.kind == "parent_child"
        ]
        return _is_acyclic(edges)
    finally:
        await resources.dispose()


@settings(
    max_examples=10,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    st.lists(
        st.tuples(
            st.integers(0, 1),
            st.sampled_from(["parent", "partner", "child"]),
        ),
        max_size=6,
    )
)
def test_quick_create_always_keeps_graph_acyclic(
    database_url: str, ops: list[tuple[int, str]]
) -> None:
    assert asyncio.run(_run_quick_create_scenario(database_url, ops)) is True
