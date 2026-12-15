from uuid import UUID, uuid4

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tree_app.domain import (
    AncestryCycleError,
    AncestryCycleSpecification,
    SelfRelationshipError,
)


def _reachable(edges: list[tuple[UUID, UUID]], start: UUID, target: UUID) -> bool:
    children: dict[UUID, set[UUID]] = {}
    for parent, child in edges:
        children.setdefault(parent, set()).add(child)
    seen: set[UUID] = set()
    stack = [start]
    while stack:
        current = stack.pop()
        if current == target:
            return True
        if current in seen:
            continue
        seen.add(current)
        stack.extend(children.get(current, ()))
    return False


def _ancestors(edges: list[tuple[UUID, UUID]], person_id: UUID) -> set[UUID]:
    parents: dict[UUID, set[UUID]] = {}
    for parent, child in edges:
        parents.setdefault(child, set()).add(parent)
    result: set[UUID] = set()
    stack = list(parents.get(person_id, ()))
    while stack:
        current = stack.pop()
        if current == person_id or current in result:
            continue
        result.add(current)
        stack.extend(parents.get(current, ()))
    return result


def test_ancestors_of_transitive_and_cycle_tolerant() -> None:
    a, b, c, d = uuid4(), uuid4(), uuid4(), uuid4()
    edges = [(a, b), (b, c), (d, c)]
    assert AncestryCycleSpecification.ancestors_of(edges, c) == {a, b, d}
    assert AncestryCycleSpecification.ancestors_of(edges, b) == {a}
    assert AncestryCycleSpecification.ancestors_of(edges, a) == set()
    assert AncestryCycleSpecification.ancestors_of(edges, uuid4()) == set()

    cyclic = [(a, b), (b, a), (b, c)]
    assert AncestryCycleSpecification.ancestors_of(cyclic, a) == {b}
    assert AncestryCycleSpecification.ancestors_of(cyclic, c) == {a, b}


def test_is_satisfied_by_and_ensure_valid() -> None:
    a, b, c, d = uuid4(), uuid4(), uuid4(), uuid4()
    edges = [(a, b), (b, c)]
    assert not AncestryCycleSpecification.is_satisfied_by(edges, a, a)
    assert not AncestryCycleSpecification.is_satisfied_by(edges, c, a)
    assert not AncestryCycleSpecification.is_satisfied_by(edges, b, a)
    assert AncestryCycleSpecification.is_satisfied_by(edges, a, c)
    assert AncestryCycleSpecification.is_satisfied_by(edges, d, a)
    assert AncestryCycleSpecification.is_satisfied_by(edges, a, b)

    AncestryCycleSpecification.ensure_valid(edges, d, a)
    AncestryCycleSpecification.ensure_valid(edges, a, b)
    with pytest.raises(SelfRelationshipError) as self_error:
        AncestryCycleSpecification.ensure_valid(edges, a, a)
    assert self_error.value.code == "self_relationship"
    with pytest.raises(AncestryCycleError) as cycle_error:
        AncestryCycleSpecification.ensure_valid(edges, c, a)
    assert cycle_error.value.code == "ancestry_cycle"


@st.composite
def _dag(draw: st.DrawFn) -> tuple[list[UUID], list[tuple[UUID, UUID]]]:
    size = draw(st.integers(min_value=1, max_value=8))
    nodes = [UUID(int=index + 1) for index in range(size)]
    all_pairs = [(i, j) for i in range(size) for j in range(i + 1, size)]
    if not all_pairs:
        return nodes, []
    chosen = draw(
        st.lists(st.sampled_from(all_pairs), unique=True, max_size=len(all_pairs))
    )
    return nodes, [(nodes[i], nodes[j]) for i, j in chosen]


@st.composite
def _dag_and_candidate(
    draw: st.DrawFn,
) -> tuple[list[UUID], list[tuple[UUID, UUID]], UUID, UUID]:
    nodes, edges = draw(_dag())
    parent = draw(st.sampled_from(nodes))
    child = draw(st.sampled_from(nodes))
    return nodes, edges, parent, child


@given(data=_dag())
@settings(max_examples=50, deadline=None)
def test_dag_cycle_detection_matches_reachability(
    data: tuple[list[UUID], list[tuple[UUID, UUID]]],
) -> None:
    nodes, edges = data
    for parent in nodes:
        for child in nodes:
            expected = parent != child and not _reachable(edges, child, parent)
            assert AncestryCycleSpecification.is_satisfied_by(edges, parent, child) is expected
            assert AncestryCycleSpecification.ancestors_of(edges, parent) == _ancestors(
                edges, parent
            )
            if parent == child:
                with pytest.raises(SelfRelationshipError):
                    AncestryCycleSpecification.ensure_valid(edges, parent, child)
            elif not expected:
                with pytest.raises(AncestryCycleError):
                    AncestryCycleSpecification.ensure_valid(edges, parent, child)
            else:
                AncestryCycleSpecification.ensure_valid(edges, parent, child)


@given(data=_dag_and_candidate())
@settings(max_examples=50, deadline=None)
def test_add_remove_readd_edge_preserves_ancestors(
    data: tuple[list[UUID], list[tuple[UUID, UUID]], UUID, UUID],
) -> None:
    nodes, edges, parent, child = data
    candidate = (parent, child)
    working = list(edges)
    initially_valid = AncestryCycleSpecification.is_satisfied_by(working, parent, child)
    assert initially_valid is (
        parent != child and not _reachable(working, child, parent)
    )
    if initially_valid and candidate not in working:
        original_ancestors = {
            node: AncestryCycleSpecification.ancestors_of(working, node) for node in nodes
        }
        working.append(candidate)
        for node in nodes:
            assert AncestryCycleSpecification.ancestors_of(working, node) == _ancestors(
                working, node
            )
        working.remove(candidate)
        for node in nodes:
            assert AncestryCycleSpecification.ancestors_of(working, node) == original_ancestors[
                node
            ]
        working.append(candidate)
        for node in nodes:
            assert AncestryCycleSpecification.ancestors_of(working, node) == _ancestors(
                working, node
            )
