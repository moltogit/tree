"""Ports for graph persistence, implemented by infrastructure adapters."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from types import TracebackType
from typing import Protocol
from uuid import UUID

from tree_app.application.ports.outbox import OutboxRepository
from tree_app.domain.entities.person import Person
from tree_app.domain.entities.tree import Tree
from tree_app.domain.entities.union import Union


@dataclass(frozen=True, slots=True)
class UndoRecord:
    """Persisted undo entry linking a token to a reversible action."""

    token: UUID
    tree_id: UUID
    action: str
    payload: dict[str, object]
    created_at: datetime
    consumed_at: datetime | None = None
    expires_at: datetime | None = None


class TreeRepository(Protocol):
    """Persistence operations for trees."""

    async def list(self) -> list[Tree]: ...

    async def get(self, tree_id: UUID) -> Tree | None: ...

    async def save(self, tree: Tree) -> None: ...


class PersonRepository(Protocol):
    """Persistence operations for persons, including soft-delete bookkeeping."""

    async def get(
        self, person_id: UUID, *, include_deleted: bool = False
    ) -> Person | None: ...

    async def list_by_tree(
        self, tree_id: UUID, *, include_deleted: bool = False
    ) -> list[Person]: ...

    async def save(self, person: Person) -> None: ...

    async def soft_delete(self, person_id: UUID, deleted_at: datetime) -> None: ...

    async def restore(self, person: Person) -> None: ...

    async def delete_permanently(self, person_id: UUID) -> None: ...

    async def neighborhood_ids(
        self, tree_id: UUID, root_person_id: UUID, depth: int
    ) -> set[UUID]: ...


class UnionRepository(Protocol):
    """Persistence operations for unions and their memberships."""

    async def get(self, union_id: UUID) -> Union | None: ...

    async def list_by_tree(self, tree_id: UUID) -> list[Union]: ...

    async def save(self, union: Union) -> None: ...

    async def delete(self, union_id: UUID) -> None: ...


class UndoRepository(Protocol):
    """Persistence operations for undo tokens."""

    async def add(self, record: UndoRecord) -> None: ...

    async def get(self, token: UUID) -> UndoRecord | None: ...

    async def mark_consumed(self, token: UUID, consumed_at: datetime) -> None: ...


class UnitOfWork(Protocol):
    """Transactional unit of work exposing the repositories."""

    @property
    def trees(self) -> TreeRepository: ...

    @property
    def persons(self) -> PersonRepository: ...

    @property
    def unions(self) -> UnionRepository: ...

    @property
    def undo(self) -> UndoRepository: ...

    @property
    def outbox(self) -> OutboxRepository: ...

    async def __aenter__(self) -> UnitOfWork: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...


class UnitOfWorkFactory(Protocol):
    """Callable factory producing a fresh unit of work per use case."""

    def __call__(self) -> UnitOfWork: ...
