"""GEDCOM import/export use cases with atomic, snapshot-backed persistence."""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tree_app.application.dto import (
    GedcomExportResult,
    GedcomImportResult,
    SubgraphView,
)
from tree_app.application.ports.outbox import GraphEvent, GraphEventType
from tree_app.application.services.graph_service import TreeService
from tree_app.domain.entities.person import Person
from tree_app.domain.entities.union import Union
from tree_app.domain.errors import NotFoundError, ValidationError
from tree_app.domain.versioning import Snapshot
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.models import (
    PersonModel,
    TreeModel,
    UndoEntryModel,
    UnionChildModel,
    UnionModel,
    UnionPartnerModel,
)
from tree_app.infrastructure.db.repositories import (
    SqlAlchemyOutboxRepository,
    SqlAlchemyPersonRepository,
    SqlAlchemyUnionRepository,
)
from tree_app.infrastructure.db.snapshots.service import SnapshotService
from tree_app.infrastructure.gedcom.exporter import (
    SUPPORTED_VERSIONS,
    export_subgraph,
)
from tree_app.infrastructure.gedcom.models import GedcomDocument
from tree_app.infrastructure.gedcom.parser import parse_gedcom

IMPORT_MODES = frozenset({"merge", "replace"})
PRE_IMPORT_LABEL = "Antes de importar GEDCOM"
PRE_IMPORT_REASON = "gedcom_import"


def _slugify_tree_name(name: str) -> str:
    normalized = (
        unicodedata.normalize("NFKD", name)
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    slug = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")
    if not slug:
        return "arbol"
    return slug[:100].rstrip("-") or "arbol"


def _build_entities(
    document: GedcomDocument,
    tree_id: UUID,
    now: datetime,
) -> tuple[list[Person], list[Union], list[str]]:
    warnings = list(document.warnings)
    persons: list[Person] = []
    person_ids_by_xref: dict[str, UUID] = {}
    for gedcom_person in document.persons:
        if gedcom_person.xref in person_ids_by_xref:
            warnings.append(
                f"Persona {gedcom_person.xref}: xref duplicado (se ignora)"
            )
            continue
        try:
            person = Person.create(
                tree_id,
                gedcom_person.display_name,
                gender=gedcom_person.gender,
                birth_date=gedcom_person.birth_date,
                death_date=gedcom_person.death_date,
                birth_place=gedcom_person.birth_place,
                death_place=gedcom_person.death_place,
                notes=gedcom_person.notes,
                now=now,
            )
        except ValidationError as exc:
            raise ValidationError(
                f"Persona {gedcom_person.xref} inválida: {exc.message}",
                code="invalid_gedcom",
            ) from exc
        persons.append(person)
        person_ids_by_xref[gedcom_person.xref] = person.id

    unions: list[Union] = []
    for family in document.families:
        partners: list[UUID] = []
        for partner_xref in family.partner_xrefs:
            partner_id = person_ids_by_xref.get(partner_xref)
            if partner_id is None:
                warnings.append(
                    f"Familia {family.xref}: pareja {partner_xref} no existe "
                    "(se ignora)"
                )
                continue
            if partner_id in partners:
                warnings.append(
                    f"Familia {family.xref}: pareja duplicada {partner_xref} "
                    "(se ignora)"
                )
                continue
            if len(partners) >= 2:
                warnings.append(
                    f"Familia {family.xref}: más de dos parejas; se omite la extra"
                )
                continue
            partners.append(partner_id)

        children: list[UUID] = []
        for child_xref in family.child_xrefs:
            child_id = person_ids_by_xref.get(child_xref)
            if child_id is None:
                warnings.append(
                    f"Familia {family.xref}: hijo/a {child_xref} no existe "
                    "(se ignora)"
                )
                continue
            if child_id in partners:
                warnings.append(
                    f"Familia {family.xref}: {child_xref} es pareja e hijo/a; "
                    "se descarta como hijo/a"
                )
                continue
            if child_id in children:
                warnings.append(
                    f"Familia {family.xref}: hijo/a duplicado/a {child_xref} "
                    "(se ignora)"
                )
                continue
            children.append(child_id)

        if not partners and not children:
            warnings.append(
                f"Familia {family.xref}: sin miembros válidos (se omite)"
            )
            continue
        try:
            union = Union.create(
                tree_id, partners=partners, children=children, now=now
            )
        except ValidationError as exc:
            warnings.append(
                f"Familia {family.xref}: unión inválida ({exc.message}); se omite"
            )
            continue
        unions.append(union)

    return persons, unions, warnings


class GedcomService:
    """Application-facing GEDCOM anti-corruption service."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        tree_service: TreeService,
        snapshot_service: SnapshotService,
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._tree_service = tree_service
        self._snapshot_service = snapshot_service
        self._settings = settings

    async def import_gedcom(
        self,
        tree_id: UUID,
        *,
        gedcom: str,
        filename: str | None = None,
        mode: str = "merge",
    ) -> GedcomImportResult:
        """Import GEDCOM into ``tree_id`` after creating a safety snapshot.

        The snapshot is committed before the graph mutation so it survives a
        failed import. The graph mutation itself is a single atomic transaction:
        any error rolls back all person/union changes.
        """
        _ = filename
        if mode not in IMPORT_MODES:
            raise ValidationError(
                "mode must be merge or replace", code="invalid_mode"
            )
        await self._tree_service.get_tree(tree_id)
        document = parse_gedcom(gedcom)
        now = datetime.now(UTC)
        persons, unions, warnings = _build_entities(document, tree_id, now)
        if not persons:
            raise ValidationError(
                "GEDCOM document contains no individuals", code="empty_gedcom"
            )

        snapshot: Snapshot = await self._snapshot_service.create_snapshot(
            tree_id,
            reason=PRE_IMPORT_REASON,
            label=PRE_IMPORT_LABEL,
        )

        async with self._session_factory() as session:
            try:
                tree_row = await session.get(TreeModel, tree_id)
                if tree_row is None:
                    raise NotFoundError("Tree not found")
                if mode == "replace":
                    await self._clear_tree_graph(session, tree_id)
                person_repository = SqlAlchemyPersonRepository(session)
                for person in persons:
                    await person_repository.save(person)
                union_repository = SqlAlchemyUnionRepository(session)
                for union in unions:
                    await union_repository.save(union)
                await session.execute(
                    update(TreeModel)
                    .where(TreeModel.id == tree_id)
                    .values(updated_at=now)
                )
                await SqlAlchemyOutboxRepository(session).append(
                    GraphEvent.create(
                        tree_id,
                        GraphEventType.GEDCOM_IMPORTED,
                        {"snapshot_id": str(snapshot.id)},
                        occurred_at=now,
                    )
                )
                await session.commit()
            except Exception:
                await session.rollback()
                raise

        return GedcomImportResult(
            tree_id=tree_id,
            imported_persons=len(persons),
            imported_unions=len(unions),
            snapshot_id=snapshot.id,
            warnings=warnings,
        )

    @staticmethod
    async def _clear_tree_graph(session: AsyncSession, tree_id: UUID) -> None:
        union_ids = select(UnionModel.id).where(UnionModel.tree_id == tree_id)
        person_ids = select(PersonModel.id).where(PersonModel.tree_id == tree_id)
        await session.execute(
            delete(UnionChildModel).where(
                or_(
                    UnionChildModel.union_id.in_(union_ids),
                    UnionChildModel.child_id.in_(person_ids),
                )
            )
        )
        await session.execute(
            delete(UnionPartnerModel).where(
                or_(
                    UnionPartnerModel.union_id.in_(union_ids),
                    UnionPartnerModel.person_id.in_(person_ids),
                )
            )
        )
        await session.execute(
            delete(UnionModel).where(UnionModel.tree_id == tree_id)
        )
        await session.execute(
            delete(PersonModel).where(PersonModel.tree_id == tree_id)
        )
        await session.execute(
            delete(UndoEntryModel).where(UndoEntryModel.tree_id == tree_id)
        )
        # Drop identity-map entries for bulk-deleted rows before inserting new
        # entities with fresh UUIDs.
        session.expunge_all()

    async def export_gedcom(
        self,
        tree_id: UUID,
        *,
        version: str = "5.5.1",
    ) -> GedcomExportResult:
        """Export the current tree graph as GEDCOM text."""
        if version not in SUPPORTED_VERSIONS:
            raise ValidationError(
                "version must be one of 5.5.1 or 7.0",
                code="invalid_gedcom_version",
            )
        view: SubgraphView = await self._tree_service.get_subgraph(tree_id)
        gedcom = export_subgraph(view, version)
        filename = f"{_slugify_tree_name(view.tree.name)}.ged"
        return GedcomExportResult(
            filename=filename,
            gedcom=gedcom,
            version=version,
        )
