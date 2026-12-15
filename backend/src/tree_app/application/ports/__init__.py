"""Application ports (protocols implemented by infrastructure adapters)."""

from tree_app.application.ports.embedding import EmbeddingPort
from tree_app.application.ports.graph import (
    PersonRepository,
    TreeRepository,
    UndoRecord,
    UndoRepository,
    UnionRepository,
    UnitOfWork,
    UnitOfWorkFactory,
)
from tree_app.application.ports.outbox import (
    GraphEvent,
    GraphEventType,
    OutboxRepository,
)
from tree_app.application.ports.readiness import ReadinessChecker
from tree_app.application.ports.storage import (
    MediaStoragePort,
    StorageError,
    StorageObjectNotFoundError,
    StorageUnavailableError,
)
from tree_app.application.ports.vector import (
    VectorDocument,
    VectorSearchResult,
    VectorStorePort,
)

__all__ = [
    "EmbeddingPort",
    "GraphEvent",
    "GraphEventType",
    "MediaStoragePort",
    "OutboxRepository",
    "PersonRepository",
    "ReadinessChecker",
    "StorageError",
    "StorageObjectNotFoundError",
    "StorageUnavailableError",
    "TreeRepository",
    "UndoRecord",
    "UndoRepository",
    "UnionRepository",
    "UnitOfWork",
    "UnitOfWorkFactory",
    "VectorDocument",
    "VectorSearchResult",
    "VectorStorePort",
]
