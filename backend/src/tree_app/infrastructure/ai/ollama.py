"""Ollama LLM and embedding adapters (chat NDJSON and /api/embed)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence

import httpx

from tree_app.application.ports.llm import (
    ChatMessage,
    EmbeddingUnavailableError,
    LLMUnavailableError,
)
from tree_app.infrastructure.ai._http import (
    DEFAULT_EMBEDDING_TIMEOUT,
    DEFAULT_LLM_TIMEOUT,
    extract_message_text,
    make_client,
    normalize_base_url,
    parse_embeddings,
    raise_model_error,
    raise_provider_http_error,
)

DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_OLLAMA_LLM_MODEL = "llama3.1"
DEFAULT_OLLAMA_EMBEDDING_MODEL = "nomic-embed-text"


def _ollama_messages(messages: Sequence[ChatMessage]) -> list[dict[str, str]]:
    return [{"role": message.role, "content": message.content} for message in messages]


class OllamaLLM:
    """Ollama chat adapter using ``POST /api/chat`` (NDJSON when streaming)."""

    def __init__(
        self,
        *,
        base_url: str = "",
        model: str = DEFAULT_OLLAMA_LLM_MODEL,
        timeout: float = DEFAULT_LLM_TIMEOUT,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = normalize_base_url(base_url, DEFAULT_OLLAMA_BASE_URL)
        self.model = model
        self.timeout = timeout
        self._transport = transport

    @property
    def _chat_url(self) -> str:
        return f"{self.base_url}/api/chat"

    def _payload(
        self,
        messages: Sequence[ChatMessage],
        *,
        stream: bool,
        temperature: float,
        max_tokens: int,
    ) -> dict[str, object]:
        return {
            "model": self.model,
            "messages": _ollama_messages(messages),
            "stream": stream,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> str:
        payload = self._payload(
            messages,
            stream=False,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        try:
            async with make_client(
                timeout=self.timeout, transport=self._transport
            ) as client:
                response = await client.post(self._chat_url, json=payload)
        except httpx.HTTPError as exc:
            raise LLMUnavailableError(f"Ollama request failed: {exc}") from exc
        if response.status_code >= 400:
            raise_provider_http_error(
                LLMUnavailableError,
                "Ollama",
                response.status_code,
                response.content,
            )
        try:
            decoded = response.json()
        except ValueError as exc:
            raise LLMUnavailableError(
                "Ollama returned an invalid JSON response"
            ) from exc
        if not isinstance(decoded, dict):
            raise_model_error(LLMUnavailableError, "Ollama", "non-object payload")
        return extract_message_text(decoded, "Ollama")

    async def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        payload = self._payload(
            messages,
            stream=True,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        try:
            async with make_client(
                timeout=self.timeout, transport=self._transport
            ) as client, client.stream(
                "POST", self._chat_url, json=payload
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    raise_provider_http_error(
                        LLMUnavailableError,
                        "Ollama",
                        response.status_code,
                        response.content,
                    )
                async for line in response.aiter_lines():
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        decoded = json.loads(stripped)
                    except ValueError as exc:
                        raise LLMUnavailableError(
                            "Ollama returned an invalid NDJSON line"
                        ) from exc
                    if not isinstance(decoded, dict):
                        continue
                    if bool(decoded.get("done")):
                        break
                    message = decoded.get("message")
                    if isinstance(message, dict):
                        content = message.get("content")
                        if isinstance(content, str) and content:
                            yield content
        except httpx.HTTPError as exc:
            raise LLMUnavailableError(f"Ollama request failed: {exc}") from exc


class OllamaEmbedding:
    """Ollama embedding adapter using modern ``POST /api/embed``."""

    def __init__(
        self,
        *,
        base_url: str = "",
        model: str = DEFAULT_OLLAMA_EMBEDDING_MODEL,
        timeout: float = DEFAULT_EMBEDDING_TIMEOUT,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = normalize_base_url(base_url, DEFAULT_OLLAMA_BASE_URL)
        self.model = model
        self.timeout = timeout
        self._transport = transport

    @property
    def _embed_url(self) -> str:
        return f"{self.base_url}/api/embed"

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        payload = {"model": self.model, "input": list(texts)}
        try:
            async with make_client(
                timeout=self.timeout, transport=self._transport
            ) as client:
                response = await client.post(self._embed_url, json=payload)
        except httpx.HTTPError as exc:
            raise EmbeddingUnavailableError(
                f"Ollama embedding request failed: {exc}"
            ) from exc
        if response.status_code >= 400:
            raise_provider_http_error(
                EmbeddingUnavailableError,
                "Ollama",
                response.status_code,
                response.content,
            )
        try:
            decoded = response.json()
        except ValueError as exc:
            raise EmbeddingUnavailableError(
                "Ollama returned an invalid JSON response"
            ) from exc
        if not isinstance(decoded, dict):
            raise_model_error(
                EmbeddingUnavailableError, "Ollama", "non-object payload"
            )
        return parse_embeddings(
            decoded.get("embeddings"),
            expected=len(texts),
            provider="Ollama",
            error_type=EmbeddingUnavailableError,
        )

    async def embed_query(self, text: str) -> list[float]:
        vectors = await self.embed([text])
        return vectors[0]
