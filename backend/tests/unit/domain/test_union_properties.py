from uuid import UUID, uuid4

from hypothesis import given, settings
from hypothesis import strategies as st

from tree_app.domain import Union, ValidationError


@st.composite
def _union_scenario(
    draw: st.DrawFn,
) -> tuple[list[UUID], list[UUID], list[UUID], list[tuple[str, UUID]]]:
    pool = [UUID(int=index + 1) for index in range(6)]
    partners = draw(st.lists(st.sampled_from(pool), unique=True, max_size=2))
    remaining = [person for person in pool if person not in partners]
    children = draw(st.lists(st.sampled_from(remaining), unique=True, max_size=3))
    actions = draw(
        st.lists(
            st.tuples(
                st.sampled_from(
                    ["add_partner", "remove_partner", "add_child", "remove_child"]
                ),
                st.sampled_from(pool),
            ),
            max_size=20,
        )
    )
    return partners, children, pool, actions


@given(data=_union_scenario())
@settings(max_examples=50, deadline=None)
def test_union_operations_preserve_invariants(
    data: tuple[list[UUID], list[UUID], list[UUID], list[tuple[str, UUID]]],
) -> None:
    partners, children, _pool, actions = data
    union = Union.create(uuid4(), partners=partners, children=children)

    for action, person in actions:
        partners_before = list(union.partners)
        children_before = list(union.children)
        try:
            if action == "add_partner":
                union.add_partner(person)
            elif action == "remove_partner":
                removed = union.remove_partner(person)
                assert removed is (person in partners_before)
            elif action == "add_child":
                union.add_child(person)
            else:
                removed = union.remove_child(person)
                assert removed is (person in children_before)
        except ValidationError:
            assert union.partners == partners_before
            assert union.children == children_before

        assert len(union.partners) <= 2
        assert len(union.partners) == len(set(union.partners))
        assert len(union.children) == len(set(union.children))
        assert set(union.partners).isdisjoint(union.children)


@given(data=_union_scenario())
@settings(max_examples=50, deadline=None)
def test_remarry_and_readd_children_roundtrip(
    data: tuple[list[UUID], list[UUID], list[UUID], list[tuple[str, UUID]]],
) -> None:
    partners, children, pool, _actions = data
    union = Union.create(uuid4(), partners=partners, children=children)
    original_partners = list(union.partners)
    original_children = list(union.children)
    candidate = next(
        person
        for person in pool
        if person not in union.partners and person not in union.children
    )

    if len(union.partners) == 2:
        removed = union.partners[-1]
        assert union.remove_partner(removed)
        union.add_partner(candidate)
        assert len(union.partners) == 2
        assert union.remove_partner(candidate)
        union.add_partner(removed)
    elif len(union.partners) == 1:
        original = union.partners[0]
        assert union.remove_partner(original)
        union.add_partner(candidate)
        assert union.remove_partner(candidate)
        union.add_partner(original)
    else:
        union.add_partner(candidate)
        assert union.remove_partner(candidate)
    assert union.partners == original_partners

    if original_children:
        child = original_children[0]
        assert union.remove_child(child)
        union.add_child(child)
    assert set(union.children) == set(original_children)
    assert len(union.children) == len(original_children)
    assert len(union.partners) <= 2
    assert len(union.partners) == len(set(union.partners))
    assert len(union.children) == len(set(union.children))
    assert set(union.partners).isdisjoint(union.children)
