"""Provider factory selecting interchangeable LLM and embedding adapters."""

from __future__ import annotations

from tree_app.application.ports.embedding import EmbeddingPort
from tree_app.application.ports.llm import LLMPort, ProviderConfigurationError
from tree_app.infrastructure.ai.deterministic import DeterministicFakeLLM
from tree_app.infrastructure.ai.gemini import (
    DEFAULT_GEMINI_BASE_URL,
    DEFAULT_GEMINI_EMBEDDING_MODEL,
    DEFAULT_GEMINI_LLM_MODEL,
    GeminiEmbedding,
    GeminiLLM,
)
from tree_app.infrastructure.ai.ollama import (
    DEFAULT_OLLAMA_EMBEDDING_MODEL,
    DEFAULT_OLLAMA_LLM_MODEL,
    OllamaEmbedding,
    OllamaLLM,
)
from tree_app.infrastructure.ai.openai_compat import (
    DEFAULT_OPENAI_EMBEDDING_MODEL,
    DEFAULT_OPENAI_LLM_MODEL,
    OpenAICompatibleEmbedding,
    OpenAICompatibleLLM,
)
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.vector.embeddings import DeterministicHashEmbedding


def _resolve_model(value: str, deterministic_default: str, default: str) -> str:
    cleaned = value.strip()
    if not cleaned or cleaned == deterministic_default:
        return default
    return cleaned


def build_llm_provider(settings: Settings) -> LLMPort:
    """Build the configured LLM provider without touching the network."""
    provider = str(settings.llm_provider)
    if provider == "deterministic":
        return DeterministicFakeLLM()
    if provider == "ollama":
        return OllamaLLM(
            base_url=settings.llm_base_url,
            model=_resolve_model(
                settings.llm_model,
                "deterministic-fake",
                DEFAULT_OLLAMA_LLM_MODEL,
            ),
        )
    if provider == "openai":
        return OpenAICompatibleLLM(
            base_url=settings.llm_base_url,
            model=_resolve_model(
                settings.llm_model,
                "deterministic-fake",
                DEFAULT_OPENAI_LLM_MODEL,
            ),
            api_key=settings.llm_api_key,
        )
    if provider == "gemini":
        return GeminiLLM(
            base_url=settings.llm_base_url or DEFAULT_GEMINI_BASE_URL,
            model=_resolve_model(
                settings.llm_model,
                "deterministic-fake",
                DEFAULT_GEMINI_LLM_MODEL,
            ),
            api_key=settings.llm_api_key,
        )
    raise ProviderConfigurationError(
        f"Unknown LLM provider: {provider!r}",
        code="provider_unavailable",
    )


def build_embedding_provider(settings: Settings) -> EmbeddingPort:
    """Build the configured embedding provider without touching the network."""
    provider = str(settings.embedding_provider)
    if provider == "deterministic":
        return DeterministicHashEmbedding(dim=settings.embedding_dim)
    if provider == "ollama":
        return OllamaEmbedding(
            base_url=settings.embedding_base_url,
            model=_resolve_model(
                settings.embedding_model,
                "deterministic-hash",
                DEFAULT_OLLAMA_EMBEDDING_MODEL,
            ),
        )
    if provider == "openai":
        return OpenAICompatibleEmbedding(
            base_url=settings.embedding_base_url,
            model=_resolve_model(
                settings.embedding_model,
                "deterministic-hash",
                DEFAULT_OPENAI_EMBEDDING_MODEL,
            ),
            api_key=settings.embedding_api_key,
        )
    if provider == "gemini":
        return GeminiEmbedding(
            base_url=settings.embedding_base_url or DEFAULT_GEMINI_BASE_URL,
            model=_resolve_model(
                settings.embedding_model,
                "deterministic-hash",
                DEFAULT_GEMINI_EMBEDDING_MODEL,
            ),
            api_key=settings.embedding_api_key,
        )
    raise ProviderConfigurationError(
        f"Unknown embedding provider: {provider!r}",
        code="provider_unavailable",
    )
