"""Integration tests for bidirectional GEDCOM import/export (W2-M4)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select

from tests.contract.http_helpers import get as http_get
from tests.contract.http_helpers import post as http_post
from tests.fakes import FakeChecker
from tree_app.application.dto import SubgraphView
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain.errors import NotFoundError, ValidationError
from tree_app.domain.value_objects.readiness import CheckState
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.models import UndoEntryModel
from tree_app.infrastructure.http import create_app

if TYPE_CHECKING:
    from tree_app.infrastructure.db.wiring import DatabaseResources

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "gedcom"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _normalize_view(
    view: SubgraphView,
) -> tuple[
    list[tuple[str, str, str | None, str | None, str | None, str | None, str | None]],
    list[tuple[tuple[str, ...], tuple[str, ...]]],
]:
    profiles: dict[
        UUID,
        tuple[
            str,
            str,
            str | None,
            str | None,
            str | None,
            str | None,
            str | None,
        ],
    ] = {}
    for person in view.persons:
        profiles[person.id] = (
            person.display_name,
            person.gender.value,
            person.birth_date.raw if person.birth_date is not None else None,
            person.death_date.raw if person.death_date is not None else None,
            person.birth_place,
            person.death_place,
            person.notes,
        )
    persons = sorted(profiles.values())
    families = sorted(
        (
            tuple(sorted(profiles[partner_id] for partner_id in union.partners)),
            tuple(profiles[child_id] for child_id in union.children),
        )
        for union in view.unions
    )
    return persons, families


async def test_import_merge_into_empty_tree_persists_fields_and_snapshot(
    db: DatabaseResources,
) -> None:
    tree_service = db.tree_service
    gedcom_service = db.gedcom_service
    tree = await tree_service.create_tree(
        name="Familia Pérez", create_root_person=False
    )

    result = await gedcom_service.import_gedcom(
        tree.tree.id,
        gedcom=_read("familia_55.ged"),
        filename="familia_55.ged",
        mode="merge",
    )

    assert result.tree_id == tree.tree.id
    assert result.imported_persons == 8
    assert result.imported_unions == 3
    assert isinstance(result.snapshot_id, UUID)
    assert result.warnings == []

    snapshots = await db.snapshot_service.list_snapshots(tree.tree.id)
    assert len(snapshots) == 1
    snapshot = snapshots[0]
    assert snapshot.id == result.snapshot_id
    assert snapshot.reason == "gedcom_import"
    assert snapshot.label == "Antes de importar GEDCOM"
    assert snapshot.person_count == 0
    assert snapshot.union_count == 0

    view = await tree_service.get_subgraph(tree.tree.id)
    assert len(view.persons) == 8
    assert len(view.unions) == 3
    assert len(view.links) == 11

    by_name = {person.display_name: person for person in view.persons}
    juan = by_name["Juan Pérez"]
    assert juan.gender.value == "male"
    assert juan.birth_date is not None
    assert juan.birth_date.raw == "1930-03-10"
    assert juan.birth_date.qualifier.value == "exact"
    assert juan.birth_place == "Rosario, Santa Fe"
    assert juan.death_date is not None
    assert juan.death_date.raw == "AFT 2000"
    assert juan.death_place == "Córdoba"
    assert juan.notes == "Fundador de la familia"
    assert juan.position is None

    maria = by_name["María Gómez"]
    assert maria.gender.value == "female"
    assert maria.birth_date is not None
    assert maria.birth_date.raw == "ABT 1932"
    assert maria.birth_date.qualifier.value == "about"

    carlos = by_name["Carlos Pérez"]
    assert carlos.birth_date is not None
    assert carlos.birth_date.raw == "BET 1955 AND 1956"
    assert carlos.birth_date.qualifier.value == "between"
    assert carlos.birth_date.end_year == 1956

    ana = by_name["Ana Díaz"]
    assert ana.birth_date is not None
    assert ana.birth_date.raw == "BEF 1960"
    assert ana.birth_date.qualifier.value == "before"

    names_by_id = {person.id: person.display_name for person in view.persons}
    family_tuples = sorted(
        (
            tuple(sorted(names_by_id[partner_id] for partner_id in union.partners)),
            tuple(names_by_id[child_id] for child_id in union.children),
        )
        for union in view.unions
    )
    assert family_tuples == [
        (("Ana Díaz", "Carlos Pérez"), ("Sofía Pérez",)),
        (("Juan Pérez", "María Gómez"), ("Carlos Pérez", "Lucía Pérez")),
        (("Lucía Pérez", "Pedro Ruiz"), ("Mateo Ruiz",)),
    ]


async def test_import_merge_preserves_existing_tree_and_root(
    db: DatabaseResources,
) -> None:
    tree_service = db.tree_service
    created = await tree_service.create_tree(name="Mi árbol")
    tree_id = created.tree.id
    assert created.root_person is not None
    root = created.root_person
    previous = (
        await tree_service.quick_create_person(tree_id, display_name="Previo")
    ).person
    await tree_service.create_link(
        tree_id, kind="partner", person_id=root.id, other_person_id=previous.id
    )
    before = await tree_service.get_subgraph(tree_id)
    before_union_ids = {union.id for union in before.unions}

    result = await db.gedcom_service.import_gedcom(
        tree_id,
        gedcom=_read("familia_70.ged"),
        mode="merge",
    )

    assert result.imported_persons == 3
    assert result.imported_unions == 1
    assert result.warnings == []

    view = await tree_service.get_subgraph(tree_id)
    names = {person.display_name for person in view.persons}
    assert {"Sin nombre", "Previo", "Elena Torres", "Mateo Silva", "Lucía Silva"} <= names
    assert len(view.persons) == 5
    assert len(view.unions) == 2
    assert before_union_ids <= {union.id for union in view.unions}

    snapshots = await db.snapshot_service.list_snapshots(tree_id)
    assert snapshots[0].id == result.snapshot_id
    assert snapshots[0].reason == "gedcom_import"
    assert snapshots[0].person_count == 2
    assert snapshots[0].union_count == 1


async def test_import_replace_replaces_graph_but_preserves_shares_snapshots_and_sources(
    db: DatabaseResources,
) -> None:
    tree_service = db.tree_service
    tree = await tree_service.create_tree(name="Reemplazo")
    tree_id = tree.tree.id
    assert tree.root_person is not None
    root = tree.root_person
    await tree_service.quick_create_person(
        tree_id,
        display_name="Extra",
        relative_to_person_id=root.id,
        relation_kind="child",
    )
    share = await db.share_service.create_share(
        tree_id, role="viewer", redact_living=True
    )
    manual_snapshot = await db.snapshot_service.create_snapshot(
        tree_id, label="Manual", reason="manual"
    )
    source = await db.source_service.create_source(
        tree_id, title="Acta antigua", person_id=root.id
    )

    result = await db.gedcom_service.import_gedcom(
        tree_id,
        gedcom=_read("familia_70.ged"),
        mode="replace",
    )

    assert result.imported_persons == 3
    assert result.imported_unions == 1
    view = await tree_service.get_subgraph(tree_id)
    assert {person.display_name for person in view.persons} == {
        "Elena Torres",
        "Mateo Silva",
        "Lucía Silva",
    }
    assert len(view.unions) == 1
    assert len(view.links) == 3

    shares = await db.share_service.list_shares(tree_id)
    assert [item.id for item in shares] == [share.id]
    assert shares[0].token == share.token

    snapshots = await db.snapshot_service.list_snapshots(tree_id)
    snapshot_ids = {item.id for item in snapshots}
    assert manual_snapshot.id in snapshot_ids
    assert result.snapshot_id in snapshot_ids
    assert any(item.reason == "gedcom_import" for item in snapshots)

    async with db.session_factory() as session:
        undo_count = await session.scalar(
            select(func.count())
            .select_from(UndoEntryModel)
            .where(UndoEntryModel.tree_id == tree_id)
        )
    assert undo_count == 0

    sources = await db.source_service.list_sources(tree_id)
    assert [item.id for item in sources] == [source.id]
    assert sources[0].person_id is None


async def test_import_snapshot_restore_reverts_to_pre_import_state(
    db: DatabaseResources,
) -> None:
    tree_service = db.tree_service
    created = await tree_service.create_tree(name="Base")
    tree_id = created.tree.id
    assert created.root_person is not None
    root = created.root_person
    extra = (
        await tree_service.quick_create_person(
            tree_id,
            display_name="Base Dos",
            relative_to_person_id=root.id,
            relation_kind="partner",
        )
    ).person
    before = _normalize_view(await tree_service.get_subgraph(tree_id))

    result = await db.gedcom_service.import_gedcom(
        tree_id, gedcom=_read("familia_55.ged"), mode="merge"
    )
    snapshots = await db.snapshot_service.list_snapshots(tree_id)
    pre_import = next(item for item in snapshots if item.id == result.snapshot_id)
    assert pre_import.person_count == 2
    assert pre_import.reason == "gedcom_import"
    assert len((await tree_service.get_subgraph(tree_id)).persons) == 10

    restored = await db.snapshot_service.restore_snapshot(
        tree_id, pre_import.id
    )
    assert restored.snapshot_id == pre_import.id
    after_view = await tree_service.get_subgraph(tree_id)
    assert _normalize_view(after_view) == before
    assert {person.id for person in after_view.persons} == {root.id, extra.id}


async def test_invalid_gedcom_and_invalid_mode_leave_tree_untouched(
    db: DatabaseResources,
) -> None:
    tree_service = db.tree_service
    created = await tree_service.create_tree(name="Intacto")
    tree_id = created.tree.id
    before = _normalize_view(await tree_service.get_subgraph(tree_id))

    with pytest.raises(ValidationError) as empty_error:
        await db.gedcom_service.import_gedcom(
            tree_id, gedcom=_read("invalido.ged"), mode="merge"
        )
    assert empty_error.value.code == "empty_gedcom"

    with pytest.raises(ValidationError) as garbage_error:
        await db.gedcom_service.import_gedcom(
            tree_id, gedcom="no es gedcom\n", mode="merge"
        )
    assert garbage_error.value.code == "invalid_gedcom"

    with pytest.raises(ValidationError) as mode_error:
        await db.gedcom_service.import_gedcom(
            tree_id, gedcom=_read("familia_70.ged"), mode="overwrite"
        )
    assert mode_error.value.code == "invalid_mode"

    assert _normalize_view(await tree_service.get_subgraph(tree_id)) == before
    assert await db.snapshot_service.list_snapshots(tree_id) == []

    with pytest.raises(NotFoundError):
        await db.gedcom_service.import_gedcom(
            UUID("00000000-0000-0000-0000-000000000000"),
            gedcom=_read("familia_70.ged"),
        )


async def test_import_malformed_gedcom_returns_warnings_and_keeps_valid_graph(
    db: DatabaseResources,
) -> None:
    tree = await db.tree_service.create_tree(
        name="Malformado", create_root_person=False
    )
    result = await db.gedcom_service.import_gedcom(
        tree.tree.id,
        gedcom=_read("malformado.ged"),
        filename="malformado.ged",
        mode="merge",
    )

    assert result.imported_persons == 2
    assert result.imported_unions == 2
    assert result.warnings
    assert any("malformada" in warning for warning in result.warnings)
    assert any("@I999@" in warning for warning in result.warnings)

    view = await db.tree_service.get_subgraph(tree.tree.id)
    assert {person.display_name for person in view.persons} == {
        "Pedro Sano",
        "Rosa Sana",
    }
    profiles, families = _normalize_view(view)
    assert len(profiles) == 2
    assert len(families) == 2


async def test_export_real_tree_and_reimport_roundtrip(db: DatabaseResources) -> None:
    tree_service = db.tree_service
    source_tree = await tree_service.create_tree(
        name="Familia Pérez", create_root_person=False
    )
    await db.gedcom_service.import_gedcom(
        source_tree.tree.id, gedcom=_read("familia_55.ged"), mode="merge"
    )
    source_view = await tree_service.get_subgraph(source_tree.tree.id)

    exported_55 = await db.gedcom_service.export_gedcom(source_tree.tree.id)
    assert exported_55.filename == "familia-perez.ged"
    assert exported_55.version == "5.5.1"
    assert "2 VERS 5.5.1" in exported_55.gedcom
    assert exported_55.gedcom.endswith("0 TRLR\n")

    exported_70 = await db.gedcom_service.export_gedcom(
        source_tree.tree.id, version="7.0"
    )
    assert exported_70.version == "7.0"
    assert "2 VERS 7.0" in exported_70.gedcom
    assert "2 FORM LINEAGE-LINKED" not in exported_70.gedcom

    destination = await tree_service.create_tree(
        name="Destino", create_root_person=False
    )
    result = await db.gedcom_service.import_gedcom(
        destination.tree.id,
        gedcom=exported_55.gedcom,
        filename=exported_55.filename,
        mode="replace",
    )
    assert result.warnings == []
    destination_view = await tree_service.get_subgraph(destination.tree.id)
    assert _normalize_view(destination_view) == _normalize_view(source_view)

    with pytest.raises(ValidationError) as bad_version:
        await db.gedcom_service.export_gedcom(source_tree.tree.id, version="5.5")
    assert bad_version.value.code == "invalid_gedcom_version"

    with pytest.raises(NotFoundError):
        await db.gedcom_service.export_gedcom(
            UUID("00000000-0000-0000-0000-000000000000")
        )


async def test_http_gedcom_endpoints_and_problem_errors(
    db: DatabaseResources,
) -> None:
    app = create_app(
        settings=Settings(
            _env_file=None,
            env="test",
            database_url="",
        ),
        readiness_service=ReadinessService(
            [FakeChecker("database", CheckState.OK)]
        ),
        tree_service=db.tree_service,
        share_service=db.share_service,
        snapshot_service=db.snapshot_service,
        source_service=db.source_service,
        gedcom_service=db.gedcom_service,
    )
    assert isinstance(app, FastAPI)
    tree = await db.tree_service.create_tree(name="HTTP GEDCOM")
    tree_id = tree.tree.id

    imported = await http_post(
        app,
        f"/api/v1/trees/{tree_id}/gedcom/import",
        json={
            "gedcom": _read("familia_70.ged"),
            "filename": "familia_70.ged",
            "mode": "merge",
        },
    )
    assert imported.status_code == 201
    payload = imported.json()
    assert set(payload) == {
        "tree_id",
        "imported_persons",
        "imported_unions",
        "snapshot_id",
        "warnings",
    }
    assert payload["tree_id"] == str(tree_id)
    assert payload["imported_persons"] == 3
    assert payload["imported_unions"] == 1
    assert payload["warnings"] == []
    UUID(payload["snapshot_id"])

    exported = await http_get(
        app, f"/api/v1/trees/{tree_id}/gedcom/export"
    )
    assert exported.status_code == 200
    assert exported.json()["filename"] == "http-gedcom.ged"
    assert exported.json()["version"] == "5.5.1"
    assert "2 VERS 5.5.1" in exported.json()["gedcom"]

    exported_70 = await http_get(
        app, f"/api/v1/trees/{tree_id}/gedcom/export?version=7.0"
    )
    assert exported_70.status_code == 200
    assert exported_70.json()["version"] == "7.0"
    assert "2 VERS 7.0" in exported_70.json()["gedcom"]

    bad_mode = await http_post(
        app,
        f"/api/v1/trees/{tree_id}/gedcom/import",
        json={"gedcom": _read("familia_70.ged"), "mode": "overwrite"},
    )
    assert bad_mode.status_code == 422
    assert bad_mode.headers["content-type"].startswith("application/problem+json")

    empty_body = await http_post(
        app, f"/api/v1/trees/{tree_id}/gedcom/import", json={}
    )
    assert empty_body.status_code == 422
    assert empty_body.headers["content-type"].startswith("application/problem+json")

    invalid_gedcom = await http_post(
        app,
        f"/api/v1/trees/{tree_id}/gedcom/import",
        json={"gedcom": _read("invalido.ged")},
    )
    assert invalid_gedcom.status_code == 422
    assert invalid_gedcom.json()["code"] == "empty_gedcom"

    bad_version = await http_get(
        app, f"/api/v1/trees/{tree_id}/gedcom/export?version=5.5"
    )
    assert bad_version.status_code == 422
    assert bad_version.headers["content-type"].startswith("application/problem+json")

    missing = await http_get(
        app, "/api/v1/trees/00000000-0000-0000-0000-000000000000/gedcom/export"
    )
    assert missing.status_code == 404
