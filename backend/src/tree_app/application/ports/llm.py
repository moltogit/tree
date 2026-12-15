"""LLM provider port and shared provider error hierarchy."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable

ChatRole = Literal["system", "user", "assistant"]


class ProviderError(Exception):
    """Base error raised by LLM or embedding providers."""

    default_code = "provider_unavailable"
    default_status = 503
    code: str
    status: int

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status: int | None = None,
    ) -> None:
        self.message = message
        self.code = code if code is not None else self.default_code
        self.status = status if status is not None else self.default_status
        super().__init__(message)


class ProviderConfigurationError(ProviderError):
    """Provider is misconfigured (missing API key, unknown provider, ...)."""

    default_code = "provider_unavailable"


class LLMUnavailableError(ProviderError):
    """The configured LLM backend failed or cannot be reached."""

    default_code = "llm_unavailable"


class EmbeddingUnavailableError(ProviderError):
    """The configured embedding backend failed or cannot be reached."""

    default_code = "embedding_unavailable"


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """A provider-agnostic chat message."""

    role: ChatRole
    content: str


@runtime_checkable
class LLMPort(Protocol):
    """Generate or stream an assistant answer from chat messages."""

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> str: ...

    def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> AsyncIterator[str]: ...
