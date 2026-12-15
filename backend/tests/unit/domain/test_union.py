from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from tree_app.domain import Union, ValidationError


def test_union_create_and_defaults() -> None:
    tree_id = uuid4()
    union_id = uuid4()
    now = datetime(2026, 1, 1, tzinfo=UTC)
    empty = Union.create(tree_id, now=now, union_id=union_id)
    assert empty.id == union_id
    assert empty.tree_id == tree_id
    assert empty.partners == []
    assert empty.children == []
    assert empty.created_at == now
    assert empty.updated_at == now

    a, b, c = uuid4(), uuid4(), uuid4()
    aware = datetime(2026, 1, 1, 3, 0, tzinfo=timezone(timedelta(hours=2)))
    union = Union.create(tree_id, [a, b], (c,), now=aware)
    assert union.partners == [a, b]
    assert union.children == [c]
    assert union.created_at == datetime(2026, 1, 1, 1, 0, tzinfo=UTC)


def test_union_direct_construction_copies_and_normalizes() -> None:
    partners = [uuid4()]
    children = [uuid4()]
    naive = datetime(2026, 1, 1)
    union = Union(
        id=uuid4(),
        tree_id=uuid4(),
        partners=partners,
        children=children,
        created_at=naive,
        updated_at=naive,
    )
    partners.append(uuid4())
    children.append(uuid4())
    assert len(union.partners) == 1
    assert len(union.children) == 1
    assert union.created_at.tzinfo is UTC


def test_union_invariants_validation() -> None:
    tree_id = uuid4()
    a, b, c = uuid4(), uuid4(), uuid4()
    with pytest.raises(ValidationError):
        Union.create(tree_id, partners=[a, b, c])
    with pytest.raises(ValidationError):
        Union.create(tree_id, partners=[a, a])
    with pytest.raises(ValidationError):
        Union.create(tree_id, children=[c, c])
    with pytest.raises(ValidationError):
        Union.create(tree_id, partners=[a], children=[a])
    with pytest.raises(ValidationError):
        Union.create("not-a-uuid")  # type: ignore[arg-type]


def test_union_add_and_remove_members() -> None:
    tree_id = uuid4()
    a, b, c, d, child = uuid4(), uuid4(), uuid4(), uuid4(), uuid4()
    now = datetime(2026, 1, 1, tzinfo=UTC)
    later = datetime(2026, 1, 2, tzinfo=UTC)
    union = Union.create(tree_id, now=now)

    union.add_partner(a, now=now)
    assert union.partners == [a]
    assert union.updated_at == now
    union.add_partner(b, now=later)
    assert union.partners == [a, b]
    assert union.updated_at == later
    with pytest.raises(ValidationError):
        union.add_partner(a)
    with pytest.raises(ValidationError):
        union.add_partner(c)
    with pytest.raises(ValidationError):
        union.add_partner(child)

    union.add_child(child, now=later)
    assert union.children == [child]
    with pytest.raises(ValidationError):
        union.add_child(child)
    with pytest.raises(ValidationError):
        union.add_child(a)

    assert union.remove_partner(c) is False
    assert union.remove_child(d) is False
    assert union.remove_partner(a, now=later) is True
    assert union.partners == [b]
    assert union.updated_at == later
    assert union.remove_child(child) is True
    assert union.children == []
    assert union.updated_at >= later
    union.add_partner(d)
    assert union.partners == [b, d]


def test_person_can_be_partner_in_multiple_unions() -> None:
    tree_id = uuid4()
    a, b, c = uuid4(), uuid4(), uuid4()
    first = Union.create(tree_id, partners=[a, b])
    second = Union.create(tree_id, partners=[a, c])
    assert a in first.partners
    assert a in second.partners
