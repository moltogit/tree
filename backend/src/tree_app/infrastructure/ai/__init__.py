"""Interchangeable AI provider adapters and factory."""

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

__all__ = [
    "DeterministicFakeLLM",
    "GeminiEmbedding",
    "GeminiLLM",
    "OllamaEmbedding",
    "OllamaLLM",
    "OpenAICompatibleEmbedding",
    "OpenAICompatibleLLM",
    "build_embedding_provider",
    "build_llm_provider",
]
