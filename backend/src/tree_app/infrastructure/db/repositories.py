"""SQLAlchemy async repository implementations for the graph ports."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from tree_app.application.ports.graph import UndoRecord
from tree_app.application.ports.outbox import GraphEvent, GraphEventType
from tree_app.domain.entities.person import Person
from tree_app.domain.entities.tree import Tree
from tree_app.domain.entities.union import Union
from tree_app.infrastructure.db.mappers import (
    person_to_domain,
    tree_to_domain,
    union_to_domain,
    write_person_fields,
    write_tree,
    write_union_fields,
)
from tree_app.infrastructure.db.models import (
    OutboxEventModel,
    PersonModel,
    TreeModel,
    UndoEntryModel,
    UnionChildModel,
    UnionModel,
    UnionPartnerModel,
)
from tree_app.infrastructure.db.queries import fetch_neighborhood_person_ids


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class SqlAlchemyTreeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(self) -> list[Tree]:
        result = await self._session.scalars(
            select(TreeModel).order_by(TreeModel.created_at, TreeModel.id)
        )
        return [tree_to_domain(row) for row in result.all()]

    async def get(self, tree_id: UUID) -> Tree | None:
        row = await self._session.get(TreeModel, tree_id)
        return tree_to_domain(row) if row is not None else None

    async def save(self, tree: Tree) -> None:
        row = await self._session.get(TreeModel, tree.id)
        if row is None:
            row = TreeModel(id=tree.id, name=tree.name)
            self._session.add(row)
        write_tree(row, tree)
        await self._session.flush()


class SqlAlchemyPersonRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(
        self, person_id: UUID, *, include_deleted: bool = False
    ) -> Person | None:
        statement = select(PersonModel).where(PersonModel.id == person_id)
        if not include_deleted:
            statement = statement.where(PersonModel.is_deleted.is_(False))
        row = await self._session.scalar(statement)
        return person_to_domain(row) if row is not None else None

    async def list_by_tree(
        self, tree_id: UUID, *, include_deleted: bool = False
    ) -> list[Person]:
        statement = select(PersonModel).where(PersonModel.tree_id == tree_id)
        if not include_deleted:
            statement = statement.where(PersonModel.is_deleted.is_(False))
        statement = statement.order_by(PersonModel.created_at, PersonModel.id)
        result = await self._session.scalars(statement)
        return [person_to_domain(row) for row in result.all()]

    async def save(self, person: Person) -> None:
        row = await self._session.get(PersonModel, person.id)
        if row is None:
            row = PersonModel(
                id=person.id,
                tree_id=person.tree_id,
                display_name=person.display_name,
                gender=person.gender.value,
                is_deleted=False,
                deleted_at=None,
                created_at=person.created_at,
                updated_at=person.updated_at,
            )
            self._session.add(row)
        write_person_fields(row, person)
        await self._session.flush()

    async def soft_delete(self, person_id: UUID, deleted_at: datetime) -> None:
        row = await self._session.get(PersonModel, person_id)
        if row is None:
            return
        row.is_deleted = True
        row.deleted_at = _ensure_utc(deleted_at)
        row.updated_at = _ensure_utc(deleted_at)
        await self._session.flush()

    async def restore(self, person: Person) -> None:
        row = await self._session.get(PersonModel, person.id)
        if row is None:
            row = PersonModel(
                id=person.id,
                tree_id=person.tree_id,
                display_name=person.display_name,
                gender=person.gender.value,
                is_deleted=False,
                deleted_at=None,
                created_at=person.created_at,
                updated_at=person.updated_at,
            )
            self._session.add(row)
        write_person_fields(row, person)
        row.is_deleted = False
        row.deleted_at = None
        await self._session.flush()

    async def delete_permanently(self, person_id: UUID) -> None:
        row = await self._session.get(PersonModel, person_id)
        if row is not None:
            await self._session.delete(row)
            await self._session.flush()

    async def neighborhood_ids(
        self, tree_id: UUID, root_person_id: UUID, depth: int
    ) -> set[UUID]:
        return await fetch_neighborhood_person_ids(
            self._session,
            tree_id=tree_id,
            root_person_id=root_person_id,
            depth=depth,
        )


class SqlAlchemyUnionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _members(self, union_id: UUID) -> tuple[list[UUID], list[UUID]]:
        partner_rows = await self._session.scalars(
            select(UnionPartnerModel)
            .where(UnionPartnerModel.union_id == union_id)
            .order_by(UnionPartnerModel.position, UnionPartnerModel.person_id)
        )
        child_rows = await self._session.scalars(
            select(UnionChildModel)
            .where(UnionChildModel.union_id == union_id)
            .order_by(UnionChildModel.position, UnionChildModel.child_id)
        )
        return (
            [row.person_id for row in partner_rows.all()],
            [row.child_id for row in child_rows.all()],
        )

    async def get(self, union_id: UUID) -> Union | None:
        row = await self._session.get(UnionModel, union_id)
        if row is None:
            return None
        partners, children = await self._members(union_id)
        return union_to_domain(row, list(partners), list(children))

    async def list_by_tree(self, tree_id: UUID) -> list[Union]:
        rows_result = await self._session.scalars(
            select(UnionModel)
            .where(UnionModel.tree_id == tree_id)
            .order_by(UnionModel.created_at, UnionModel.id)
        )
        rows = list(rows_result.all())
        if not rows:
            return []
        union_ids = [row.id for row in rows]
        partner_result = await self._session.scalars(
            select(UnionPartnerModel)
            .where(UnionPartnerModel.union_id.in_(union_ids))
            .order_by(
                UnionPartnerModel.union_id,
                UnionPartnerModel.position,
                UnionPartnerModel.person_id,
            )
        )
        child_result = await self._session.scalars(
            select(UnionChildModel)
            .where(UnionChildModel.union_id.in_(union_ids))
            .order_by(
                UnionChildModel.union_id,
                UnionChildModel.position,
                UnionChildModel.child_id,
            )
        )
        partners_by_union: dict[UUID, list[UUID]] = {union_id: [] for union_id in union_ids}
        children_by_union: dict[UUID, list[UUID]] = {union_id: [] for union_id in union_ids}
        for partner_row in partner_result.all():
            partners_by_union[partner_row.union_id].append(partner_row.person_id)
        for child_row in child_result.all():
            children_by_union[child_row.union_id].append(child_row.child_id)
        return [
            union_to_domain(
                row,
                list(partners_by_union[row.id]),
                list(children_by_union[row.id]),
            )
            for row in rows
        ]

    async def save(self, union: Union) -> None:
        row = await self._session.get(UnionModel, union.id)
        if row is None:
            row = UnionModel(id=union.id, tree_id=union.tree_id)
            self._session.add(row)
        write_union_fields(row, union)
        existing_partners = await self._session.scalars(
            select(UnionPartnerModel).where(
                UnionPartnerModel.union_id == union.id
            )
        )
        for partner_item in existing_partners.all():
            await self._session.delete(partner_item)
        existing_children = await self._session.scalars(
            select(UnionChildModel).where(UnionChildModel.union_id == union.id)
        )
        for child_item in existing_children.all():
            await self._session.delete(child_item)
        await self._session.flush()
        for position, person_id in enumerate(union.partners):
            self._session.add(
                UnionPartnerModel(
                    union_id=union.id, person_id=person_id, position=position
                )
            )
        for position, child_id in enumerate(union.children):
            self._session.add(
                UnionChildModel(
                    union_id=union.id, child_id=child_id, position=position
                )
            )
        await self._session.flush()

    async def delete(self, union_id: UUID) -> None:
        row = await self._session.get(UnionModel, union_id)
        if row is not None:
            await self._session.delete(row)
            await self._session.flush()


class SqlAlchemyUndoRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, record: UndoRecord) -> None:
        row = UndoEntryModel(
            token=record.token,
            tree_id=record.tree_id,
            action=record.action,
            payload=record.payload,
            created_at=_ensure_utc(record.created_at),
            consumed_at=(
                _ensure_utc(record.consumed_at)
                if record.consumed_at is not None
                else None
            ),
            expires_at=(
                _ensure_utc(record.expires_at)
                if record.expires_at is not None
                else None
            ),
        )
        self._session.add(row)
        await self._session.flush()

    async def get(self, token: UUID) -> UndoRecord | None:
        row = await self._session.get(UndoEntryModel, token)
        if row is None:
            return None
        payload: dict[str, object]
        if isinstance(row.payload, dict):
            payload = {str(key): value for key, value in row.payload.items()}
        else:
            payload = {}
        return UndoRecord(
            token=row.token,
            tree_id=row.tree_id,
            action=row.action,
            payload=payload,
            created_at=_ensure_utc(row.created_at),
            consumed_at=(
                _ensure_utc(row.consumed_at)
                if row.consumed_at is not None
                else None
            ),
            expires_at=(
                _ensure_utc(row.expires_at)
                if row.expires_at is not None
                else None
            ),
        )

    async def mark_consumed(self, token: UUID, consumed_at: datetime) -> None:
        row = await self._session.get(UndoEntryModel, token)
        if row is not None:
            row.consumed_at = _ensure_utc(consumed_at)
            await self._session.flush()


class SqlAlchemyOutboxRepository:
    """Transactional outbox repository bound to a single AsyncSession."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def append(self, event: GraphEvent) -> None:
        payload: dict[str, object] = dict(event.payload)
        self._session.add(
            OutboxEventModel(
                id=event.id,
                tree_id=event.tree_id,
                type=event.type.value,
                payload=payload,
                occurred_at=_ensure_utc(event.occurred_at),
                processed_at=None,
                attempts=0,
                last_error=None,
            )
        )
        await self._session.flush()

    async def claim_pending(self, limit: int = 20) -> list[GraphEvent]:
        if limit <= 0:
            return []
        statement = (
            select(OutboxEventModel)
            .where(OutboxEventModel.processed_at.is_(None))
            .order_by(OutboxEventModel.occurred_at, OutboxEventModel.id)
            .with_for_update(skip_locked=True)
            .limit(limit)
        )
        result = await self._session.scalars(statement)
        events: list[GraphEvent] = []
        for row in result.all():
            raw_payload = row.payload if isinstance(row.payload, dict) else {}
            payload = {str(key): value for key, value in raw_payload.items()}
            events.append(
                GraphEvent(
                    id=row.id,
                    tree_id=row.tree_id,
                    type=GraphEventType(row.type),
                    occurred_at=_ensure_utc(row.occurred_at),
                    payload=payload,
                )
            )
        return events

    async def mark_processed(
        self, event_id: UUID, processed_at: datetime
    ) -> None:
        await self._session.execute(
            update(OutboxEventModel)
            .where(OutboxEventModel.id == event_id)
            .values(
                processed_at=_ensure_utc(processed_at),
                last_error=None,
            )
        )
        await self._session.flush()

    async def mark_failed(self, event_id: UUID, error: str) -> None:
        await self._session.execute(
            update(OutboxEventModel)
            .where(OutboxEventModel.id == event_id)
            .values(
                attempts=OutboxEventModel.attempts + 1,
                last_error=error[:4000],
            )
        )
        await self._session.flush()
