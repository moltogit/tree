from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from tree_app.domain import Tree, ValidationError


def test_tree_create_and_utc_normalization() -> None:
    tree_id = uuid4()
    aware = datetime(2026, 1, 2, 3, 4, tzinfo=timezone(timedelta(hours=-3)))
    tree = Tree.create("  Mi árbol  ", tree_id=tree_id, now=aware)
    assert tree.id == tree_id
    assert tree.name == "Mi árbol"
    assert tree.created_at == datetime(2026, 1, 2, 6, 4, tzinfo=UTC)
    assert tree.updated_at == tree.created_at


def test_tree_naive_datetimes_are_assumed_utc() -> None:
    naive = datetime(2026, 1, 2, 3, 4)
    tree = Tree(id=uuid4(), name="Familia", created_at=naive, updated_at=naive)
    assert tree.created_at == datetime(2026, 1, 2, 3, 4, tzinfo=UTC)
    assert tree.updated_at.tzinfo is UTC
    assert Tree.create("Familia").created_at.tzinfo is UTC


def test_tree_name_validation() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    with pytest.raises(ValidationError):
        Tree(id=uuid4(), name="   ", created_at=now, updated_at=now)
    with pytest.raises(ValidationError):
        Tree.create("x" * 201, now=now)
    assert Tree.create("x" * 200, now=now).name == "x" * 200


def test_tree_rename_updates_name_and_updated_at() -> None:
    created = datetime(2026, 1, 1, tzinfo=UTC)
    renamed_at = datetime(2026, 2, 1, 12, 0, tzinfo=timezone(timedelta(hours=2)))
    tree = Tree.create("Original", now=created)
    tree.rename("  Nuevo  ", now=renamed_at)
    assert tree.name == "Nuevo"
    assert tree.updated_at == datetime(2026, 2, 1, 10, 0, tzinfo=UTC)
    assert tree.created_at == created


def test_tree_rename_default_now_and_failure_keeps_state() -> None:
    tree = Tree.create("Original", now=datetime(2026, 1, 1, tzinfo=UTC))
    previous = tree.updated_at
    with pytest.raises(ValidationError):
        tree.rename("   ")
    assert tree.name == "Original"
    assert tree.updated_at == previous
    tree.rename("Válido")
    assert tree.name == "Válido"
    assert tree.updated_at >= previous
