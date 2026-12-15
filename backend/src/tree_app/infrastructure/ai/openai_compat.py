"""OpenAI-compatible LLM and embedding adapters (/chat/completions, /embeddings)."""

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
    make_client,
    normalize_base_url,
    parse_embeddings,
    raise_model_error,
    raise_provider_http_error,
    require_api_key,
)

DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_OPENAI_LLM_MODEL = "gpt-4o-mini"
DEFAULT_OPENAI_EMBEDDING_MODEL = "text-embedding-3-small"


def _openai_messages(messages: Sequence[ChatMessage]) -> list[dict[str, str]]:
    return [{"role": message.role, "content": message.content} for message in messages]


class OpenAICompatibleLLM:
    """Generic OpenAI-compatible chat completions adapter with SSE streaming."""

    def __init__(
        self,
        *,
        base_url: str = "",
        model: str = DEFAULT_OPENAI_LLM_MODEL,
        api_key: str = "",
        timeout: float = DEFAULT_LLM_TIMEOUT,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = normalize_base_url(base_url, DEFAULT_OPENAI_BASE_URL)
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self._transport = transport

    @property
    def _chat_url(self) -> str:
        return f"{self.base_url}/chat/completions"

    def _headers(self) -> dict[str, str]:
        key = require_api_key(self.api_key, "OpenAI-compatible")
        return {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }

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
            "messages": _openai_messages(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": stream,
        }

    @staticmethod
    def _delta_text(decoded: object) -> str | None:
        if not isinstance(decoded, dict):
            return None
        choices = decoded.get("choices")
        if not isinstance(choices, list) or not choices:
            return None
        first = choices[0]
        if not isinstance(first, dict):
            return None
        delta = first.get("delta")
        if isinstance(delta, dict):
            content = delta.get("content")
            if isinstance(content, str) and content:
                return content
        message = first.get("message")
        if isinstance(message, dict):
            content = message.get("content")
            if isinstance(content, str) and content:
                return content
        return None

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> str:
        headers = self._headers()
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
                response = await client.post(
                    self._chat_url, headers=headers, json=payload
                )
        except httpx.HTTPError as exc:
            raise LLMUnavailableError(
                f"OpenAI-compatible request failed: {exc}"
            ) from exc
        if response.status_code >= 400:
            raise_provider_http_error(
                LLMUnavailableError,
                "OpenAI-compatible",
                response.status_code,
                response.content,
            )
        try:
            decoded = response.json()
        except ValueError as exc:
            raise LLMUnavailableError(
                "OpenAI-compatible returned an invalid JSON response"
            ) from exc
        if not isinstance(decoded, dict):
            raise_model_error(
                LLMUnavailableError, "OpenAI-compatible", "non-object payload"
            )
        choices = decoded.get("choices")
        if not isinstance(choices, list) or not choices:
            raise_model_error(
                LLMUnavailableError, "OpenAI-compatible", "missing choices"
            )
        first = choices[0]
        if not isinstance(first, dict):
            raise_model_error(
                LLMUnavailableError, "OpenAI-compatible", "invalid choice"
            )
        message = first.get("message")
        if isinstance(message, dict):
            content = message.get("content")
            if isinstance(content, str):
                return content
        raise_model_error(
            LLMUnavailableError, "OpenAI-compatible", "missing message content"
        )

    async def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        headers = self._headers()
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
                "POST", self._chat_url, headers=headers, json=payload
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    raise_provider_http_error(
                        LLMUnavailableError,
                        "OpenAI-compatible",
                        response.status_code,
                        response.content,
                    )
                async for line in response.aiter_lines():
                    stripped = line.strip()
                    if not stripped or stripped.startswith(":"):
                        continue
                    if not stripped.startswith("data:"):
                        continue
                    data = stripped[len("data:") :].strip()
                    if data == "[DONE]":
                        break
                    try:
                        decoded = json.loads(data)
                    except ValueError as exc:
                        raise LLMUnavailableError(
                            "OpenAI-compatible returned an invalid SSE event"
                        ) from exc
                    text = self._delta_text(decoded)
                    if text:
                        yield text
        except httpx.HTTPError as exc:
            raise LLMUnavailableError(
                f"OpenAI-compatible request failed: {exc}"
            ) from exc


class OpenAICompatibleEmbedding:
    """OpenAI-compatible embeddings adapter using ``POST /embeddings``."""

    def __init__(
        self,
        *,
        base_url: str = "",
        model: str = DEFAULT_OPENAI_EMBEDDING_MODEL,
        api_key: str = "",
        timeout: float = DEFAULT_EMBEDDING_TIMEOUT,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = normalize_base_url(base_url, DEFAULT_OPENAI_BASE_URL)
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self._transport = transport

    @property
    def _embed_url(self) -> str:
        return f"{self.base_url}/embeddings"

    def _headers(self) -> dict[str, str]:
        key = require_api_key(self.api_key, "OpenAI-compatible")
        return {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        headers = self._headers()
        if not texts:
            return []
        payload = {"model": self.model, "input": list(texts)}
        try:
            async with make_client(
                timeout=self.timeout, transport=self._transport
            ) as client:
                response = await client.post(
                    self._embed_url, headers=headers, json=payload
                )
        except httpx.HTTPError as exc:
            raise EmbeddingUnavailableError(
                f"OpenAI-compatible embedding request failed: {exc}"
            ) from exc
        if response.status_code >= 400:
            raise_provider_http_error(
                EmbeddingUnavailableError,
                "OpenAI-compatible",
                response.status_code,
                response.content,
            )
        try:
            decoded = response.json()
        except ValueError as exc:
            raise EmbeddingUnavailableError(
                "OpenAI-compatible returned an invalid JSON response"
            ) from exc
        if not isinstance(decoded, dict):
            raise_model_error(
                EmbeddingUnavailableError,
                "OpenAI-compatible",
                "non-object payload",
            )
        data = decoded.get("data")
        if not isinstance(data, list):
            raise_model_error(
                EmbeddingUnavailableError,
                "OpenAI-compatible",
                "missing data list",
            )
        indexed: list[tuple[int, object]] = []
        for position, item in enumerate(data):
            if not isinstance(item, dict):
                raise_model_error(
                    EmbeddingUnavailableError,
                    "OpenAI-compatible",
                    "invalid embedding item",
                )
            raw_index = item.get("index", position)
            index = raw_index if isinstance(raw_index, int) else position
            indexed.append((index, item.get("embedding")))
        indexed.sort(key=lambda pair: pair[0])
        vectors = [vector for _, vector in indexed]
        return parse_embeddings(
            vectors,
            expected=len(texts),
            provider="OpenAI-compatible",
            error_type=EmbeddingUnavailableError,
        )

    async def embed_query(self, text: str) -> list[float]:
        vectors = await self.embed([text])
        return vectors[0]
