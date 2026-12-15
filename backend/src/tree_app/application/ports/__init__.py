"""Application ports (protocols implemented by infrastructure adapters)."""

from tree_app.application.ports.embedding import EmbeddingPort
from tree_app.application.ports.external_genealogy import (
    ExternalGenealogyPort,
    ExternalPersonCandidate,
    ExternalProviderError,
)
from tree_app.application.ports.graph import (
    PersonRepository,
    TreeRepository,
    UndoRecord,
    UndoRepository,
    UnionRepository,
    UnitOfWork,
    UnitOfWorkFactory,
)
from tree_app.application.ports.llm import (
    ChatMessage,
    EmbeddingUnavailableError,
    LLMPort,
    LLMUnavailableError,
    ProviderConfigurationError,
    ProviderError,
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
    "ChatMessage",
    "EmbeddingPort",
    "EmbeddingUnavailableError",
    "ExternalGenealogyPort",
    "ExternalPersonCandidate",
    "ExternalProviderError",
    "GraphEvent",
    "GraphEventType",
    "LLMPort",
    "LLMUnavailableError",
    "MediaStoragePort",
    "OutboxRepository",
    "PersonRepository",
    "ProviderConfigurationError",
    "ProviderError",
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
