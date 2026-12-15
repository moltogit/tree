"""Integration tests for tree snapshots and atomic restore (W2-M2)."""

from __future__ import annotations

import asyncio
import copy
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from tests.contract.http_helpers import get as http_get
from tests.contract.http_helpers import post as http_post
from tests.fakes import FakeChecker
from tree_app.application.services.graph_service import TreeService
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain import (
    FuzzyDate,
    Gender,
    NotFoundError,
    Point,
    Snapshot,
    ValidationError,
)
from tree_app.domain.value_objects.readiness import CheckState
from tree_app.infrastructure.auth.service import ShareService
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.models import (
    PersonModel,
    SnapshotModel,
    UndoEntryModel,
)
from tree_app.infrastructure.db.repositories import SqlAlchemyUnionRepository
from tree_app.infrastructure.http import create_app

if TYPE_CHECKING:
    from tree_app.infrastructure.db.wiring import DatabaseResources


async def _build_family(svc: TreeService) -> tuple[UUID, dict[str, UUID]]:
    tree_id = (await svc.create_tree(name="Familia", create_root_person=False)).tree.id
    ids: dict[str, UUID] = {}
    for key, name in (
        ("ana", "Ana"),
        ("beto", "Beto"),
        ("carla", "Carla"),
        ("diego", "Diego"),
        ("elena", "Elena"),
        ("fabian", "Fabián"),
    ):
        person = (await svc.quick_create_person(tree_id, display_name=name)).person
        ids[key] = person.id

    await svc.update_person(
        ids["ana"],
        {
            "gender": Gender.FEMALE,
            "birth_date": FuzzyDate.parse("1940-05-12"),
            "birth_place": "Rosario",
            "notes": "Madre",
            "position": Point(10.5, 20.25),
        },
    )
    await svc.update_person(
        ids["beto"],
        {
            "gender": Gender.MALE,
            "birth_date": FuzzyDate.parse("1942"),
            "death_date": FuzzyDate.parse("2010"),
            "death_place": "Córdoba",
            "position": Point(-3.0, 4.5),
        },
    )
    await svc.update_person(
        ids["carla"],
        {
            "gender": Gender.FEMALE,
            "birth_date": FuzzyDate.parse("ABT 1945"),
            "birth_place": "Santa Fe",
        },
    )
    await svc.update_person(
        ids["diego"], {"birth_date": FuzzyDate.parse("1970-01-01")}
    )
    await svc.update_person(
        ids["elena"], {"birth_date": FuzzyDate.parse("1975-06")}
    )
    await svc.update_person(
        ids["fabian"], {"birth_date": FuzzyDate.parse("1972-11-30")}
    )

    await svc.create_link(
        tree_id, kind="partner", person_id=ids["ana"], other_person_id=ids["beto"]
    )
    await svc.create_link(
        tree_id,
        kind="parent_child",
        person_id=ids["ana"],
        other_person_id=ids["diego"],
    )
    await svc.create_link(
        tree_id,
        kind="parent_child",
        person_id=ids["beto"],
        other_person_id=ids["fabian"],
    )
    await svc.create_link(
        tree_id, kind="partner", person_id=ids["ana"], other_person_id=ids["carla"]
    )
    await svc.create_link(
        tree_id,
        kind="parent_child",
        person_id=ids["carla"],
        other_person_id=ids["elena"],
    )
    return tree_id, ids


async def test_create_snapshot_counts_payload_and_list_order(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    snapshot_service = db.snapshot_service
    tree_id, _ = await _build_family(svc)

    before = await svc.get_subgraph(tree_id)
    assert len(before.persons) == 6
    assert len(before.unions) == 2
    assert len(before.links) == 8

    snapshot = await snapshot_service.create_snapshot(
        tree_id, label="  Base familiar  ", reason="manual"
    )
    assert isinstance(snapshot, Snapshot)
    assert snapshot.tree_id == tree_id
    assert snapshot.label == "Base familiar"
    assert snapshot.reason == "manual"
    assert snapshot.person_count == 6
    assert snapshot.union_count == 2
    assert snapshot.created_at.tzinfo is not None

    async with db.session_factory() as session:
        row = await session.get(SnapshotModel, snapshot.id)
        assert row is not None
        payload = row.payload
        assert payload["version"] == 1
        assert payload["tree_id"] == str(tree_id)
        persons = payload["persons"]
        unions = payload["unions"]
        assert isinstance(persons, list)
        assert isinstance(unions, list)
        assert len(persons) == 6
        assert len(unions) == 2
        by_name = {person["display_name"]: person for person in persons}
        ana_payload = by_name["Ana"]
        assert ana_payload["gender"] == "female"
        assert ana_payload["birth_date"]["raw"] == "1940-05-12"
        assert ana_payload["birth_date"]["year"] == 1940
        assert ana_payload["birth_date"]["month"] == 5
        assert ana_payload["birth_date"]["day"] == 12
        assert ana_payload["birth_place"] == "Rosario"
        assert ana_payload["notes"] == "Madre"
        assert ana_payload["position"] == {"x": 10.5, "y": 20.25}
        assert ana_payload["created_at"]
        assert ana_payload["updated_at"]
        beto_payload = by_name["Beto"]
        assert beto_payload["death_date"]["raw"] == "2010"
        assert beto_payload["death_place"] == "Córdoba"
        for union_payload in unions:
            assert union_payload["tree_id"] == str(tree_id)
            assert "partners" in union_payload
            assert "children" in union_payload

    await asyncio.sleep(0.01)
    second = await snapshot_service.create_snapshot(tree_id, reason="second")
    listed = await snapshot_service.list_snapshots(tree_id)
    assert [item.id for item in listed] == [second.id, snapshot.id]

    unknown_tree = uuid4()
    with pytest.raises(NotFoundError):
        await snapshot_service.create_snapshot(unknown_tree)
    with pytest.raises(NotFoundError):
        await snapshot_service.list_snapshots(unknown_tree)
    with pytest.raises(NotFoundError):
        await snapshot_service.restore_snapshot(unknown_tree, snapshot.id)
    with pytest.raises(ValidationError):
        await snapshot_service.create_snapshot(tree_id, label="x" * 201)
    with pytest.raises(ValidationError):
        await snapshot_service.create_snapshot(tree_id, reason="x" * 201)


async def test_restore_exact_and_pre_restore_backup(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    snapshot_service = db.snapshot_service
    tree_id, ids = await _build_family(svc)
    before = await svc.get_subgraph(tree_id)
    base = await snapshot_service.create_snapshot(tree_id, label="Base")

    deleted = await svc.delete_person(ids["diego"])
    await svc.update_person(
        ids["ana"],
        {
            "display_name": "Ana Cambiada",
            "notes": "Cambiada",
            "position": Point(99.0, 99.0),
        },
    )
    nuevo = (await svc.quick_create_person(tree_id, display_name="Nuevo")).person
    await svc.create_link(
        tree_id,
        kind="partner",
        person_id=ids["elena"],
        other_person_id=nuevo.id,
    )
    mutated = await svc.get_subgraph(tree_id)
    assert mutated.persons != before.persons
    assert mutated.unions != before.unions

    result = await snapshot_service.restore_snapshot(tree_id, base.id)
    assert result.snapshot_id == base.id
    assert result.backup_snapshot_id is not None
    assert result.restored_at.tzinfo is not None
    assert result.restored_at.utcoffset() is not None
    assert result.restored_at.utcoffset().total_seconds() == 0  # type: ignore[union-attr]
    restored = await svc.get_subgraph(tree_id)
    assert restored.persons == before.persons
    assert restored.unions == before.unions
    assert restored.links == before.links
    assert restored.tree.name == before.tree.name
    assert restored.tree.created_at == before.tree.created_at
    assert restored.tree.updated_at == result.restored_at

    async with db.session_factory() as session:
        diego_row = await session.get(PersonModel, ids["diego"])
        assert diego_row is not None
        assert diego_row.is_deleted is False
        assert diego_row.deleted_at is None
        nuevo_row = await session.get(PersonModel, nuevo.id)
        assert nuevo_row is None

    snapshots = await snapshot_service.list_snapshots(tree_id)
    assert snapshots[0].id == result.backup_snapshot_id
    backup = snapshots[0]
    assert backup.reason == "pre_restore"
    assert backup.label == "Antes de restaurar"
    assert backup.person_count == len(mutated.persons)
    assert backup.union_count == len(mutated.unions)
    assert backup.created_at >= base.created_at

    # The automatic backup can be restored to return to the mutated state.
    undo_restore = await snapshot_service.restore_snapshot(
        tree_id, backup.id
    )
    assert undo_restore.snapshot_id == backup.id
    assert undo_restore.backup_snapshot_id is not None
    assert undo_restore.backup_snapshot_id not in (
        base.id,
        backup.id,
    )
    back_to_mutated = await svc.get_subgraph(tree_id)
    assert back_to_mutated.persons == mutated.persons
    assert back_to_mutated.unions == mutated.unions
    assert back_to_mutated.links == mutated.links

    # Old undo token emitted before restore is gone after restore.
    with pytest.raises(NotFoundError):
        await svc.undo(tree_id, deleted.undo_token)


async def test_restore_empty_tree_and_soft_deleted_persons(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    snapshot_service = db.snapshot_service
    tree_id = (
        await svc.create_tree(name="Vacío", create_root_person=False)
    ).tree.id
    empty_snapshot = await snapshot_service.create_snapshot(
        tree_id, label="Vacío"
    )
    assert empty_snapshot.person_count == 0
    assert empty_snapshot.union_count == 0

    first = (await svc.quick_create_person(tree_id, display_name="Uno")).person
    second = (await svc.quick_create_person(tree_id, display_name="Dos")).person
    full_snapshot = await snapshot_service.create_snapshot(tree_id, label="Dos")
    original = await svc.get_subgraph(tree_id)
    original_first = next(p for p in original.persons if p.id == first.id)

    await svc.delete_person(first.id)
    await snapshot_service.restore_snapshot(tree_id, empty_snapshot.id)
    empty = await svc.get_subgraph(tree_id)
    assert empty.persons == []
    assert empty.unions == []
    assert empty.links == []
    async with db.session_factory() as session:
        assert await session.get(PersonModel, first.id) is None
        assert await session.get(PersonModel, second.id) is None

    await snapshot_service.restore_snapshot(tree_id, full_snapshot.id)
    back = await svc.get_subgraph(tree_id)
    assert back.persons == original.persons
    assert back.unions == original.unions
    assert back.links == original.links
    assert next(p for p in back.persons if p.id == first.id) == original_first
    async with db.session_factory() as session:
        row = await session.get(PersonModel, first.id)
        assert row is not None
        assert row.is_deleted is False
        assert row.deleted_at is None

    # Soft-deleted rows that are not part of the snapshot are removed on restore.
    extra = (await svc.quick_create_person(tree_id, display_name="Extra")).person
    await svc.delete_person(extra.id)
    await snapshot_service.restore_snapshot(tree_id, full_snapshot.id)
    async with db.session_factory() as session:
        assert await session.get(PersonModel, extra.id) is None
        listed = await snapshot_service.list_snapshots(tree_id)
        latest_backup = listed[0]
        assert latest_backup.reason == "pre_restore"
        assert latest_backup.person_count == 2
    final = await svc.get_subgraph(tree_id)
    assert final.persons == original.persons
    assert back.tree.updated_at <= final.tree.updated_at


async def test_restore_snapshot_belongs_to_tree_and_missing_snapshot(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    snapshot_service = db.snapshot_service
    tree_a, _ = await _build_family(svc)
    tree_b = (await svc.create_tree(name="Otro", create_root_person=False)).tree.id
    snap_a = await snapshot_service.create_snapshot(tree_a)

    with pytest.raises(NotFoundError) as exc_info:
        await snapshot_service.restore_snapshot(tree_b, snap_a.id)
    assert exc_info.value.code == "snapshot_not_found"
    with pytest.raises(NotFoundError) as exc_info:
        await snapshot_service.restore_snapshot(tree_a, uuid4())
    assert exc_info.value.code == "snapshot_not_found"
    assert await snapshot_service.list_snapshots(tree_b) == []


async def test_restore_corrupt_payload_is_atomic_without_backup(
    db: DatabaseResources,
) -> None:
    svc = db.tree_service
    snapshot_service = db.snapshot_service
    tree_id, ids = await _build_family(svc)
    good = await snapshot_service.create_snapshot(tree_id, label="Buena")
    await svc.update_person(ids["ana"], {"display_name": "Cambiada"})
    mutated = await svc.get_subgraph(tree_id)

    async with db.session_factory() as session:
        row = await session.get(SnapshotModel, good.id)
        assert row is not None
        corrupted: dict[str, object] = copy.deepcopy(row.payload)
        unions = corrupted["unions"]
        assert isinstance(unions, list)
        first_union = unions[0]
        assert isinstance(first_union, dict)
        children = list(first_union["children"])
        children.append(str(uuid4()))
        first_union["children"] = children
        row.payload = corrupted
        await session.commit()

    with pytest.raises(ValidationError):
        await snapshot_service.restore_snapshot(tree_id, good.id)

    after_failure = await svc.get_subgraph(tree_id)
    assert after_failure.persons == mutated.persons
    assert after_failure.unions == mutated.unions
    assert after_failure.links == mutated.links
    assert after_failure.tree.updated_at == mutated.tree.updated_at
    snapshots = await snapshot_service.list_snapshots(tree_id)
    assert [snapshot.id for snapshot in snapshots] == [good.id]

    async with db.session_factory() as session:
        count = await session.scalar(
            select(func.count()).select_from(SnapshotModel)
        )
        assert count == 1


async def test_restore_mid_transaction_failure_rolls_back_everything(
    db: DatabaseResources,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    svc = db.tree_service
    snapshot_service = db.snapshot_service
    tree_id, ids = await _build_family(svc)
    good = await snapshot_service.create_snapshot(tree_id, label="Buena")
    await svc.update_person(ids["ana"], {"display_name": "Cambiada"})
    mutated = await svc.get_subgraph(tree_id)

    async def _fail_save(self: Any, union: Any) -> None:
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(SqlAlchemyUnionRepository, "save", _fail_save)
    with pytest.raises(RuntimeError):
        await snapshot_service.restore_snapshot(tree_id, good.id)
    monkeypatch.undo()

    current = await svc.get_subgraph(tree_id)
    assert current.persons == mutated.persons
    assert current.unions == mutated.unions
    assert current.links == mutated.links
    assert current.tree.updated_at == mutated.tree.updated_at
    snapshots = await snapshot_service.list_snapshots(tree_id)
    assert [snapshot.id for snapshot in snapshots] == [good.id]


async def test_restore_preserves_share_links_and_clears_undo_entries(
    db: DatabaseResources,
    database_url: str,
) -> None:
    svc = db.tree_service
    snapshot_service = db.snapshot_service
    settings = Settings(
        env="test",
        database_url=database_url,
        database_pool_size=2,
        database_echo=False,
    )
    share_service = ShareService(db.session_factory, svc, settings)
    tree_id = (await svc.create_tree(name="Compartido", create_root_person=True)).tree.id
    snapshot = await snapshot_service.create_snapshot(tree_id)
    created = await svc.quick_create_person(tree_id, display_name="Temporal")
    share = await share_service.create_share(
        tree_id, role="editor", redact_living=False
    )

    async with db.session_factory() as session:
        assert await session.scalar(
            select(func.count())
            .select_from(UndoEntryModel)
            .where(UndoEntryModel.tree_id == tree_id)
        ) == 1

    result = await snapshot_service.restore_snapshot(tree_id, snapshot.id)
    assert result.backup_snapshot_id is not None

    subgraph = await svc.get_subgraph(tree_id)
    assert created.person.id not in {person.id for person in subgraph.persons}
    async with db.session_factory() as session:
        assert await session.scalar(
            select(func.count())
            .select_from(UndoEntryModel)
            .where(UndoEntryModel.tree_id == tree_id)
        ) == 0
    with pytest.raises(NotFoundError):
        await svc.undo(tree_id, created.undo_token)

    shares = await share_service.list_shares(tree_id)
    assert [item.id for item in shares] == [share.id]
    resolved = await share_service.resolve_active_share(
        share.token, require_editor=True
    )
    assert resolved.id == share.id
    assert resolved.tree_id == tree_id
    shared = await share_service.get_shared_tree(share.token)
    assert shared.subgraph.tree.id == tree_id
    assert shared.subgraph.persons == subgraph.persons


async def test_snapshot_http_flow_and_error_codes(
    db: DatabaseResources, database_url: str
) -> None:
    settings = Settings(
        env="test",
        database_url=database_url,
        database_pool_size=2,
        database_echo=False,
    )
    app = create_app(
        settings=settings,
        readiness_service=ReadinessService(
            [FakeChecker("database", CheckState.OK)]
        ),
        tree_service=db.tree_service,
        share_service=db.share_service,
        snapshot_service=db.snapshot_service,
    )

    created_tree = await http_post(app, "/api/v1/trees", json={"name": "HTTP"})
    tree_id = created_tree.json()["tree"]["id"]

    created = await http_post(
        app,
        f"/api/v1/trees/{tree_id}/snapshots",
        json={"label": "Manual", "reason": "test"},
    )
    assert created.status_code == 201
    snapshot_id = created.json()["id"]
    assert created.json()["person_count"] == 1

    listed = await http_get(app, f"/api/v1/trees/{tree_id}/snapshots")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["snapshots"]] == [snapshot_id]

    restored = await http_post(
        app, f"/api/v1/trees/{tree_id}/snapshots/{snapshot_id}/restore"
    )
    assert restored.status_code == 200
    body = restored.json()
    assert body["snapshot_id"] == snapshot_id
    assert body["backup_snapshot_id"] is not None

    missing = await http_post(
        app, f"/api/v1/trees/{tree_id}/snapshots/{uuid4()}/restore"
    )
    assert missing.status_code == 404
    assert missing.headers["content-type"].startswith("application/problem+json")
    assert missing.json()["code"] == "snapshot_not_found"

    missing_tree = await http_get(
        app, f"/api/v1/trees/{uuid4()}/snapshots"
    )
    assert missing_tree.status_code == 404
    assert missing_tree.json()["code"] == "not_found"

    invalid = await http_post(
        app, f"/api/v1/trees/{tree_id}/snapshots", json={"label": "x" * 201}
    )
    assert invalid.status_code == 422
