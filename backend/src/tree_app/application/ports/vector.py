"""Vector store port used by the Graph-RAG indexing pipeline."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol, runtime_checkable
from uuid import UUID


@dataclass(frozen=True, slots=True)
class VectorDocument:
    """A persisted RAG document for a person."""

    id: UUID
    tree_id: UUID
    person_id: UUID
    doc_type: str
    content: str
    metadata: dict[str, object]
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class VectorSearchResult:
    """A similarity search hit with cosine score in [0, 1] (best effort)."""

    document_id: UUID
    tree_id: UUID
    person_id: UUID
    content: str
    score: float
    metadata: dict[str, object] = field(default_factory=dict)


@runtime_checkable
class VectorStorePort(Protocol):
    """Persistence and similarity search operations over rag_documents."""

    async def upsert_document(
        self,
        tree_id: UUID,
        person_id: UUID,
        content: str,
        embedding: Sequence[float],
        metadata: Mapping[str, object] | None = None,
        doc_type: str = "person_context",
    ) -> UUID: ...

    async def delete_document(
        self,
        tree_id: UUID,
        person_id: UUID,
        doc_type: str = "person_context",
    ) -> bool: ...

    async def delete_missing(
        self,
        tree_id: UUID,
        active_person_ids: set[UUID],
        doc_type: str = "person_context",
    ) -> int: ...

    async def search_similar(
        self,
        tree_id: UUID,
        query_embedding: Sequence[float],
        limit: int = 5,
        min_score: float | None = None,
    ) -> list[VectorSearchResult]: ...

    async def get_document(
        self,
        tree_id: UUID,
        person_id: UUID,
        doc_type: str = "person_context",
    ) -> VectorDocument | None: ...

    async def count_documents(self, tree_id: UUID) -> int: ...

    async def list_document_embeddings(
        self, tree_id: UUID, doc_type: str = "person_context"
    ) -> dict[UUID, list[float]]: ...

    async def list_documents(
        self, tree_id: UUID, doc_type: str = "person_context"
    ) -> list[VectorDocument]: ...
