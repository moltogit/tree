"""Unit tests for the interchangeable AI provider factory."""

from __future__ import annotations

import pytest

from tree_app.application.ports.llm import ProviderConfigurationError
from tree_app.infrastructure.ai.deterministic import DeterministicFakeLLM
from tree_app.infrastructure.ai.factory import (
    build_embedding_provider,
    build_llm_provider,
)
from tree_app.infrastructure.ai.gemini import GeminiEmbedding, GeminiLLM
from tree_app.infrastructure.ai.ollama import OllamaEmbedding, OllamaLLM
from tree_app.infrastructure.ai.openai_compat import (
    OpenAICompatibleEmbedding,
    OpenAICompatibleLLM,
)
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.vector.embeddings import DeterministicHashEmbedding
from tree_app.infrastructure.vector.embeddings import (
    build_embedding_provider as legacy_build_embedding_provider,
)


def test_deterministic_factory_defaults_and_legacy_helper() -> None:
    settings = Settings(_env_file=None, embedding_dim=24)
    llm = build_llm_provider(settings)
    embedding = build_embedding_provider(settings)
    assert isinstance(llm, DeterministicFakeLLM)
    assert isinstance(embedding, DeterministicHashEmbedding)
    assert embedding.dim == 24
    legacy = legacy_build_embedding_provider(settings)
    assert isinstance(legacy, DeterministicHashEmbedding)
    assert legacy.dim == 24


@pytest.mark.parametrize("provider", ["ollama", "openai", "gemini"])
def test_factory_builds_remote_llm_and_embedding_with_defaults(
    provider: str,
) -> None:
    settings = Settings(
        _env_file=None,
        llm_provider=provider,
        embedding_provider=provider,
    )
    llm = build_llm_provider(settings)
    embedding = build_embedding_provider(settings)

    if provider == "ollama":
        assert isinstance(llm, OllamaLLM)
        assert isinstance(embedding, OllamaEmbedding)
        assert llm.base_url == "http://localhost:11434"
        assert embedding.base_url == "http://localhost:11434"
        assert llm.model == "llama3.1"
        assert embedding.model == "nomic-embed-text"
    elif provider == "openai":
        assert isinstance(llm, OpenAICompatibleLLM)
        assert isinstance(embedding, OpenAICompatibleEmbedding)
        assert llm.base_url == "https://api.openai.com/v1"
        assert embedding.base_url == "https://api.openai.com/v1"
        assert llm.model == "gpt-4o-mini"
        assert embedding.model == "text-embedding-3-small"
    else:
        assert isinstance(llm, GeminiLLM)
        assert isinstance(embedding, GeminiEmbedding)
        assert (
            llm.base_url
            == "https://generativelanguage.googleapis.com/v1beta"
        )
        assert embedding.base_url == llm.base_url
        assert llm.model == "gemini-2.0-flash"
        assert embedding.model == "gemini-embedding-001"


def test_factory_passes_explicit_models_urls_and_keys() -> None:
    settings = Settings(
        _env_file=None,
        llm_provider="openai",
        llm_model="custom-chat",
        llm_base_url="https://llm.example/v1/",
        llm_api_key="llm-secret",
        embedding_provider="gemini",
        embedding_model="custom-embed",
        embedding_base_url="https://embed.example/v1beta/",
        embedding_api_key="embed-secret",
    )
    llm = build_llm_provider(settings)
    embedding = build_embedding_provider(settings)
    assert isinstance(llm, OpenAICompatibleLLM)
    assert llm.model == "custom-chat"
    assert llm.base_url == "https://llm.example/v1"
    assert llm.api_key == "llm-secret"
    assert isinstance(embedding, GeminiEmbedding)
    assert embedding.model == "custom-embed"
    assert embedding.base_url == "https://embed.example/v1beta"
    assert embedding.api_key == "embed-secret"


def test_factory_rejects_unknown_provider() -> None:
    settings = Settings.model_construct(
        llm_provider="bogus",
        embedding_provider="bogus",
    )
    with pytest.raises(ProviderConfigurationError) as llm_error:
        build_llm_provider(settings)
    assert "Unknown LLM provider" in llm_error.value.message
    assert llm_error.value.code == "provider_unavailable"
    with pytest.raises(ProviderConfigurationError) as embed_error:
        build_embedding_provider(settings)
    assert "Unknown embedding provider" in embed_error.value.message
    assert embed_error.value.code == "provider_unavailable"
