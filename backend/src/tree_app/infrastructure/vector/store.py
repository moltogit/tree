"""PostgreSQL + pgvector implementation of the vector store port."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tree_app.application.ports.vector import (
    VectorDocument,
    VectorSearchResult,
)


def _serialize_vector(values: Sequence[float]) -> str:
    return "[" + ",".join(repr(float(value)) for value in values) + "]"


def _as_uuid(value: object) -> UUID:
    if isinstance(value, UUID):
        return value
    return UUID(str(value))


def _parse_metadata(value: object) -> dict[str, object]:
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except ValueError:
            return {}
        value = decoded
    if isinstance(value, dict):
        return {str(key): item for key, item in value.items()}
    return {}


def _parse_embedding(value: object) -> list[float] | None:
    """Decode pgvector values returned as text, list or numpy array."""
    if value is None:
        return None
    if isinstance(value, str):
        text_value = value.strip()
        if not text_value:
            return None
        try:
            decoded = json.loads(text_value)
        except ValueError:
            # Pgvector ``[1,2,3]`` is valid JSON, but tolerate spaces fallbacks.
            trimmed = text_value.strip("[]")
            if not trimmed:
                return None
            try:
                return [float(part) for part in trimmed.split(",")]
            except ValueError:
                return None
        if isinstance(decoded, list):
            return [float(part) for part in decoded]
        return None
    if isinstance(value, (list, tuple)):
        return [float(part) for part in value]
    if isinstance(value, Iterable):
        return [float(part) for part in value]
    return None


class PgVectorStore:
    """SQLAlchemy/pgvector adapter for rag_documents with HNSW cosine search."""

    def __init__(
        self, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        self._session_factory = session_factory

    async def upsert_document(
        self,
        tree_id: UUID,
        person_id: UUID,
        content: str,
        embedding: Sequence[float],
        metadata: Mapping[str, object] | None = None,
        doc_type: str = "person_context",
    ) -> UUID:
        identifier = uuid4()
        payload_metadata = dict(metadata) if metadata is not None else {}
        statement = text(
            """
            INSERT INTO rag_documents (
                id, tree_id, person_id, doc_type, content, embedding,
                metadata, updated_at
            )
            VALUES (
                :id, :tree_id, :person_id, :doc_type, :content,
                CAST(:embedding AS vector), CAST(:metadata AS jsonb), now()
            )
            ON CONFLICT (tree_id, person_id, doc_type)
            DO UPDATE SET
                content = EXCLUDED.content,
                embedding = EXCLUDED.embedding,
                metadata = EXCLUDED.metadata,
                updated_at = now()
            RETURNING id
            """
        )
        async with self._session_factory() as session:
            try:
                result = await session.execute(
                    statement,
                    {
                        "id": identifier,
                        "tree_id": tree_id,
                        "person_id": person_id,
                        "doc_type": doc_type,
                        "content": content,
                        "embedding": _serialize_vector(embedding),
                        "metadata": json.dumps(payload_metadata),
                    },
                )
                returned: object = result.scalar_one()
                await session.commit()
            except Exception:
                await session.rollback()
                raise
        return _as_uuid(returned)

    async def delete_document(
        self,
        tree_id: UUID,
        person_id: UUID,
        doc_type: str = "person_context",
    ) -> bool:
        statement = text(
            """
            DELETE FROM rag_documents
            WHERE tree_id = :tree_id
              AND person_id = :person_id
              AND doc_type = :doc_type
            """
        )
        async with self._session_factory() as session:
            try:
                result = await session.execute(
                    statement,
                    {
                        "tree_id": tree_id,
                        "person_id": person_id,
                        "doc_type": doc_type,
                    },
                )
                deleted = int(getattr(result, "rowcount", 0) or 0)
                await session.commit()
            except Exception:
                await session.rollback()
                raise
        return deleted > 0

    async def delete_missing(
        self,
        tree_id: UUID,
        active_person_ids: set[UUID],
        doc_type: str = "person_context",
    ) -> int:
        params: dict[str, object] = {
            "tree_id": tree_id,
            "doc_type": doc_type,
        }
        if active_person_ids:
            statement = text(
                """
                DELETE FROM rag_documents
                WHERE tree_id = :tree_id
                  AND doc_type = :doc_type
                  AND person_id NOT IN :active_ids
                """
            ).bindparams(bindparam("active_ids", expanding=True))
            params["active_ids"] = list(active_person_ids)
        else:
            statement = text(
                """
                DELETE FROM rag_documents
                WHERE tree_id = :tree_id
                  AND doc_type = :doc_type
                """
            )
        async with self._session_factory() as session:
            try:
                result = await session.execute(statement, params)
                deleted = int(getattr(result, "rowcount", 0) or 0)
                await session.commit()
            except Exception:
                await session.rollback()
                raise
        return deleted

    async def search_similar(
        self,
        tree_id: UUID,
        query_embedding: Sequence[float],
        limit: int = 5,
        min_score: float | None = None,
    ) -> list[VectorSearchResult]:
        if limit <= 0:
            return []
        serialized = _serialize_vector(query_embedding)
        params: dict[str, object] = {
            "query": serialized,
            "tree_id": tree_id,
            "limit": limit,
        }
        statement_sql = (
            "SELECT id, tree_id, person_id, content, metadata, "
            "1 - (embedding <=> CAST(:query AS vector)) AS score "
            "FROM rag_documents WHERE tree_id = :tree_id"
        )
        if min_score is not None:
            statement_sql += (
                " AND 1 - (embedding <=> CAST(:query AS vector)) >= :min_score"
            )
            params["min_score"] = float(min_score)
        statement_sql += (
            " ORDER BY embedding <=> CAST(:query AS vector) LIMIT :limit"
        )
        async with self._session_factory() as session:
            result = await session.execute(text(statement_sql), params)
            rows = result.mappings().all()
        return [
            VectorSearchResult(
                document_id=_as_uuid(row["id"]),
                tree_id=_as_uuid(row["tree_id"]),
                person_id=_as_uuid(row["person_id"]),
                content=str(row["content"]),
                score=float(row["score"]),
                metadata=_parse_metadata(row["metadata"]),
            )
            for row in rows
        ]

    async def get_document(
        self,
        tree_id: UUID,
        person_id: UUID,
        doc_type: str = "person_context",
    ) -> VectorDocument | None:
        statement = text(
            """
            SELECT id, tree_id, person_id, doc_type, content, metadata,
                   updated_at
            FROM rag_documents
            WHERE tree_id = :tree_id
              AND person_id = :person_id
              AND doc_type = :doc_type
            """
        )
        async with self._session_factory() as session:
            result = await session.execute(
                statement,
                {
                    "tree_id": tree_id,
                    "person_id": person_id,
                    "doc_type": doc_type,
                },
            )
            row = result.mappings().first()
        if row is None:
            return None
        updated_at = row["updated_at"]
        if not isinstance(updated_at, datetime):
            updated_at = datetime.fromisoformat(str(updated_at))
        return VectorDocument(
            id=_as_uuid(row["id"]),
            tree_id=_as_uuid(row["tree_id"]),
            person_id=_as_uuid(row["person_id"]),
            doc_type=str(row["doc_type"]),
            content=str(row["content"]),
            metadata=_parse_metadata(row["metadata"]),
            updated_at=updated_at,
        )

    async def count_documents(self, tree_id: UUID) -> int:
        statement = text(
            "SELECT count(*) FROM rag_documents WHERE tree_id = :tree_id"
        )
        async with self._session_factory() as session:
            value = await session.scalar(statement, {"tree_id": tree_id})
        return int(value or 0)

    async def list_documents(
        self, tree_id: UUID, doc_type: str = "person_context"
    ) -> list[VectorDocument]:
        statement = text(
            """
            SELECT id, tree_id, person_id, doc_type, content, metadata,
                   updated_at
            FROM rag_documents
            WHERE tree_id = :tree_id AND doc_type = :doc_type
            ORDER BY person_id
            """
        )
        async with self._session_factory() as session:
            result = await session.execute(
                statement, {"tree_id": tree_id, "doc_type": doc_type}
            )
            rows = result.mappings().all()
        documents: list[VectorDocument] = []
        for row in rows:
            updated_at = row["updated_at"]
            if not isinstance(updated_at, datetime):
                updated_at = datetime.fromisoformat(str(updated_at))
            documents.append(
                VectorDocument(
                    id=_as_uuid(row["id"]),
                    tree_id=_as_uuid(row["tree_id"]),
                    person_id=_as_uuid(row["person_id"]),
                    doc_type=str(row["doc_type"]),
                    content=str(row["content"]),
                    metadata=_parse_metadata(row["metadata"]),
                    updated_at=updated_at,
                )
            )
        return documents

    async def list_document_embeddings(
        self, tree_id: UUID, doc_type: str = "person_context"
    ) -> dict[UUID, list[float]]:
        """Load every indexed person embedding for a tree in one query."""
        statement = text(
            """
            SELECT person_id, embedding
            FROM rag_documents
            WHERE tree_id = :tree_id
              AND doc_type = :doc_type
            """
        )
        async with self._session_factory() as session:
            result = await session.execute(
                statement, {"tree_id": tree_id, "doc_type": doc_type}
            )
            rows = result.mappings().all()
        embeddings: dict[UUID, list[float]] = {}
        for row in rows:
            parsed = _parse_embedding(row["embedding"])
            if parsed is not None:
                embeddings[_as_uuid(row["person_id"])] = parsed
        return embeddings
