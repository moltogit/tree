from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from tree_app.domain import Person, Snapshot, TreeSnapshotPayload, Union, ValidationError
from tree_app.domain.versioning import SnapshotRestoreSpecification


def _person(tree_id):
    return Person.create(tree_id, "Ana", now=datetime(2026, 1, 1, tzinfo=UTC))


def _union(tree_id, partners, children):
    return Union.create(
        tree_id,
        partners=partners,
        children=children,
        now=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_snapshot_create_defaults_and_normalization() -> None:
    tree_id = uuid4()
    snapshot_id = uuid4()
    naive = datetime(2026, 1, 2, 3, 4, 5)
    snapshot = Snapshot.create(
        tree_id,
        label="  Antes de importar  ",
        reason="  manual ",
        person_count=2,
        union_count=1,
        now=naive,
        snapshot_id=snapshot_id,
    )
    assert snapshot.id == snapshot_id
    assert snapshot.tree_id == tree_id
    assert snapshot.label == "Antes de importar"
    assert snapshot.reason == "manual"
    assert snapshot.person_count == 2
    assert snapshot.union_count == 1
    assert snapshot.created_at == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)

    defaults = Snapshot.create(tree_id)
    assert defaults.label is None
    assert defaults.reason is None
    assert defaults.person_count == 0
    assert defaults.union_count == 0
    assert defaults.created_at.tzinfo is UTC

    offset = datetime(2026, 1, 2, 3, 0, tzinfo=timezone(timedelta(hours=-3)))
    direct = Snapshot(
        id=uuid4(),
        tree_id=tree_id,
        label="",
        reason="ok",
        created_at=offset,
        person_count=0,
        union_count=0,
    )
    assert direct.created_at == datetime(2026, 1, 2, 6, 0, tzinfo=UTC)
    assert direct.label == ""
    assert len(Snapshot.create(tree_id, label="x" * 200).label or "") == 200


def test_snapshot_validation_rules() -> None:
    tree_id = uuid4()
    now = datetime(2026, 1, 1, tzinfo=UTC)
    base = {
        "id": uuid4(),
        "tree_id": tree_id,
        "label": None,
        "reason": None,
        "created_at": now,
        "person_count": 0,
        "union_count": 0,
    }
    with pytest.raises(ValidationError):
        Snapshot(**(base | {"id": "not-a-uuid"}))
    with pytest.raises(ValidationError):
        Snapshot(**(base | {"tree_id": "not-a-uuid"}))
    with pytest.raises(ValidationError):
        Snapshot(**(base | {"label": "x" * 201}))
    with pytest.raises(ValidationError):
        Snapshot(**(base | {"reason": "x" * 201}))
    with pytest.raises(ValidationError):
        Snapshot(**(base | {"label": 123}))
    with pytest.raises(ValidationError):
        Snapshot(**(base | {"person_count": -1}))
    with pytest.raises(ValidationError):
        Snapshot(**(base | {"union_count": True}))
    with pytest.raises(ValidationError):
        Snapshot(**(base | {"union_count": "1"}))
    with pytest.raises(ValidationError):
        Snapshot(**(base | {"created_at": "2026-01-01"}))


def test_tree_snapshot_payload_validation() -> None:
    tree_id = uuid4()
    anchor = _person(tree_id)
    partner = _person(tree_id)
    child = _person(tree_id)
    union = _union(tree_id, [anchor.id, partner.id], [child.id])
    payload = TreeSnapshotPayload.from_entities(
        tree_id, [anchor, partner, child], [union]
    )
    assert payload.tree_id == tree_id
    assert payload.persons == [anchor, partner, child]
    assert payload.unions == [union]
    SnapshotRestoreSpecification.validate(payload)

    with pytest.raises(ValidationError):
        TreeSnapshotPayload(tree_id="bad", persons=[], unions=[])

    other = _person(uuid4())
    with pytest.raises(ValidationError):
        TreeSnapshotPayload(tree_id=tree_id, persons=[anchor, anchor], unions=[])
    with pytest.raises(ValidationError):
        TreeSnapshotPayload(tree_id=tree_id, persons=[anchor, other], unions=[])
    with pytest.raises(ValidationError):
        TreeSnapshotPayload(
            tree_id=tree_id, persons=["bad"], unions=[]  # type: ignore[list-item]
        )

    with pytest.raises(ValidationError):
        TreeSnapshotPayload(
            tree_id=tree_id,
            persons=[anchor, partner, child],
            unions=[union, union],
        )
    foreign_union = _union(uuid4(), [], [])
    with pytest.raises(ValidationError):
        TreeSnapshotPayload(
            tree_id=tree_id,
            persons=[anchor, partner, child],
            unions=[foreign_union],
        )
    missing_member_union = _union(tree_id, [anchor.id], [uuid4()])
    with pytest.raises(ValidationError):
        TreeSnapshotPayload(
            tree_id=tree_id,
            persons=[anchor],
            unions=[missing_member_union],
        )

    corrupted = _union(tree_id, [anchor.id], [child.id])
    corrupted.partners = [anchor.id, anchor.id]
    with pytest.raises(ValidationError):
        TreeSnapshotPayload(
            tree_id=tree_id,
            persons=[anchor, child],
            unions=[corrupted],
        )

    overlap = _union(tree_id, [anchor.id], [child.id])
    overlap.children = [anchor.id]
    with pytest.raises(ValidationError):
        TreeSnapshotPayload(
            tree_id=tree_id,
            persons=[anchor],
            unions=[overlap],
        )

    too_many = _union(tree_id, [anchor.id], [])
    too_many.partners = [anchor.id, partner.id, child.id]
    with pytest.raises(ValidationError):
        TreeSnapshotPayload(
            tree_id=tree_id,
            persons=[anchor, partner, child],
            unions=[too_many],
        )

    duplicate_children = _union(tree_id, [anchor.id], [child.id])
    duplicate_children.children = [child.id, child.id]
    with pytest.raises(ValidationError):
        TreeSnapshotPayload(
            tree_id=tree_id,
            persons=[anchor, child],
            unions=[duplicate_children],
        )
