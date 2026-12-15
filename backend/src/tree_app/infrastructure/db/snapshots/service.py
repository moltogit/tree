"""Snapshot persistence service: capture, list and atomic restore."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tree_app.application.dto import RestoreSnapshotResult
from tree_app.application.ports.outbox import GraphEvent, GraphEventType
from tree_app.application.serialization import (
    tree_snapshot_from_payload,
    tree_snapshot_to_payload,
)
from tree_app.application.services.graph_service import TreeService
from tree_app.domain._common import utc_now
from tree_app.domain.errors import NotFoundError, ValidationError
from tree_app.domain.versioning import Snapshot, TreeSnapshotPayload
from tree_app.infrastructure.db.models import (
    PersonModel,
    SnapshotModel,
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

PRE_RESTORE_LABEL = "Antes de restaurar"
PRE_RESTORE_REASON = "pre_restore"


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _snapshot_from_row(row: SnapshotModel) -> Snapshot:
    return Snapshot(
        id=row.id,
        tree_id=row.tree_id,
        label=row.label,
        reason=row.reason,
        created_at=_ensure_utc(row.created_at),
        person_count=row.person_count,
        union_count=row.union_count,
    )


class SnapshotService:
    """Use cases for tree snapshots (mementos) and atomic restore."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        tree_service: TreeService,
    ) -> None:
        self._session_factory = session_factory
        self._tree_service = tree_service

    async def _capture_payload(
        self, session: AsyncSession, tree_id: UUID
    ) -> TreeSnapshotPayload:
        person_repository = SqlAlchemyPersonRepository(session)
        union_repository = SqlAlchemyUnionRepository(session)
        persons = await person_repository.list_by_tree(tree_id)
        unions = await union_repository.list_by_tree(tree_id)
        return TreeSnapshotPayload.from_entities(
            tree_id=tree_id, persons=persons, unions=unions
        )

    @staticmethod
    async def _insert_snapshot(
        session: AsyncSession,
        snapshot: Snapshot,
        payload: TreeSnapshotPayload,
    ) -> None:
        await session.execute(
            insert(SnapshotModel).values(
                id=snapshot.id,
                tree_id=snapshot.tree_id,
                label=snapshot.label,
                reason=snapshot.reason,
                created_at=_ensure_utc(snapshot.created_at),
                person_count=snapshot.person_count,
                union_count=snapshot.union_count,
                payload=tree_snapshot_to_payload(payload),
            )
        )

    async def create_snapshot(
        self,
        tree_id: UUID,
        *,
        label: str | None = None,
        reason: str | None = None,
    ) -> Snapshot:
        """Capture the current active graph of a tree as a new snapshot."""
        await self._tree_service.get_tree(tree_id)
        now = utc_now()
        async with self._session_factory() as session:
            try:
                payload = await self._capture_payload(session, tree_id)
                snapshot = Snapshot.create(
                    tree_id,
                    label=label,
                    reason=reason,
                    person_count=len(payload.persons),
                    union_count=len(payload.unions),
                    now=now,
                )
                await self._insert_snapshot(session, snapshot, payload)
                await session.commit()
            except Exception:
                await session.rollback()
                raise
        return snapshot

    async def list_snapshots(self, tree_id: UUID) -> list[Snapshot]:
        """List snapshots of a tree, newest first with id as tiebreaker."""
        await self._tree_service.get_tree(tree_id)
        async with self._session_factory() as session:
            result = await session.scalars(
                select(SnapshotModel)
                .where(SnapshotModel.tree_id == tree_id)
                .order_by(
                    SnapshotModel.created_at.desc(), SnapshotModel.id.desc()
                )
            )
            return [_snapshot_from_row(row) for row in result.all()]

    async def restore_snapshot(
        self, tree_id: UUID, snapshot_id: UUID
    ) -> RestoreSnapshotResult:
        """Atomically restore a tree to a snapshot, backing up current state."""
        await self._tree_service.get_tree(tree_id)
        now = utc_now()
        async with self._session_factory() as session:
            try:
                tree_row = await session.get(TreeModel, tree_id)
                if tree_row is None:
                    raise NotFoundError("Tree not found")
                row = await session.scalar(
                    select(SnapshotModel).where(
                        SnapshotModel.id == snapshot_id,
                        SnapshotModel.tree_id == tree_id,
                    )
                )
                if row is None:
                    raise NotFoundError(
                        "Snapshot not found", code="snapshot_not_found"
                    )
                payload = tree_snapshot_from_payload(row.payload)
                if payload.tree_id != tree_id:
                    raise ValidationError(
                        "Snapshot payload belongs to another tree"
                    )

                backup_payload = await self._capture_payload(session, tree_id)
                backup = Snapshot.create(
                    tree_id,
                    label=PRE_RESTORE_LABEL,
                    reason=PRE_RESTORE_REASON,
                    person_count=len(backup_payload.persons),
                    union_count=len(backup_payload.unions),
                    now=now,
                )
                await self._insert_snapshot(session, backup, backup_payload)
                await self._replace_graph(session, tree_id, payload, now)
                await SqlAlchemyOutboxRepository(session).append(
                    GraphEvent.create(
                        tree_id,
                        GraphEventType.TREE_RESTORED,
                        {"snapshot_id": str(snapshot_id)},
                        occurred_at=now,
                    )
                )
                await session.commit()
            except Exception:
                await session.rollback()
                raise
        return RestoreSnapshotResult(
            snapshot_id=snapshot_id,
            restored_at=now,
            backup_snapshot_id=backup.id,
        )

    async def _replace_graph(
        self,
        session: AsyncSession,
        tree_id: UUID,
        payload: TreeSnapshotPayload,
        restored_at: datetime,
    ) -> None:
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
        await session.execute(
            update(TreeModel)
            .where(TreeModel.id == tree_id)
            .values(updated_at=restored_at)
        )
        # Drop identity-map entries for the bulk-deleted rows so reinserting
        # snapshot entities with their original UUIDs is clean.
        session.expunge_all()

        person_repository = SqlAlchemyPersonRepository(session)
        for person in payload.persons:
            await person_repository.save(person)
        union_repository = SqlAlchemyUnionRepository(session)
        for union in payload.unions:
            await union_repository.save(union)
