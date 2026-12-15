"""Google Gemini LLM and embedding adapters (generateContent/embedContent)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from typing import Any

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
    raise_model_error,
    raise_provider_http_error,
    require_api_key,
)

DEFAULT_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_GEMINI_LLM_MODEL = "gemini-2.0-flash"
DEFAULT_GEMINI_EMBEDDING_MODEL = "gemini-embedding-001"


def _gemini_payload(
    messages: Sequence[ChatMessage],
    *,
    temperature: float,
    max_tokens: int,
) -> dict[str, object]:
    system_parts: list[str] = []
    contents: list[dict[str, object]] = []
    for message in messages:
        if message.role == "system":
            system_parts.append(message.content)
            continue
        role = "model" if message.role == "assistant" else "user"
        contents.append(
            {"role": role, "parts": [{"text": message.content}]}
        )
    payload: dict[str, object] = {
        "contents": contents,
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        },
    }
    if system_parts:
        payload["systemInstruction"] = {
            "parts": [{"text": "\n\n".join(system_parts)}]
        }
    return payload


def _extract_candidate_text(payload: object) -> str | None:
    if not isinstance(payload, dict):
        return None
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return None
    first = candidates[0]
    if not isinstance(first, dict):
        return None
    content = first.get("content")
    if not isinstance(content, dict):
        return None
    parts = content.get("parts")
    if not isinstance(parts, list):
        return None
    texts: list[str] = []
    for part in parts:
        if isinstance(part, dict):
            text = part.get("text")
            if isinstance(text, str):
                texts.append(text)
    if not texts:
        return None
    return "".join(texts)


class GeminiLLM:
    """Gemini generateContent/streamGenerateContent adapter."""

    def __init__(
        self,
        *,
        base_url: str = "",
        model: str = DEFAULT_GEMINI_LLM_MODEL,
        api_key: str = "",
        timeout: float = DEFAULT_LLM_TIMEOUT,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = normalize_base_url(base_url, DEFAULT_GEMINI_BASE_URL)
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self._transport = transport

    def _url(self, action: str) -> str:
        return f"{self.base_url}/models/{self.model}:{action}"

    def _params(self) -> dict[str, str]:
        key = require_api_key(self.api_key, "Gemini")
        return {"key": key}

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> str:
        params = self._params()
        payload = _gemini_payload(
            messages, temperature=temperature, max_tokens=max_tokens
        )
        try:
            async with make_client(
                timeout=self.timeout, transport=self._transport
            ) as client:
                response = await client.post(
                    self._url("generateContent"), params=params, json=payload
                )
        except httpx.HTTPError as exc:
            raise LLMUnavailableError(f"Gemini request failed: {exc}") from exc
        if response.status_code >= 400:
            raise_provider_http_error(
                LLMUnavailableError,
                "Gemini",
                response.status_code,
                response.content,
            )
        try:
            decoded = response.json()
        except ValueError as exc:
            raise LLMUnavailableError(
                "Gemini returned an invalid JSON response"
            ) from exc
        text = _extract_candidate_text(decoded)
        if text is None:
            raise_model_error(
                LLMUnavailableError, "Gemini", "missing candidate text"
            )
        return text

    async def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        params = self._params()
        params["alt"] = "sse"
        payload = _gemini_payload(
            messages, temperature=temperature, max_tokens=max_tokens
        )
        try:
            async with make_client(
                timeout=self.timeout, transport=self._transport
            ) as client, client.stream(
                "POST",
                self._url("streamGenerateContent"),
                params=params,
                json=payload,
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    raise_provider_http_error(
                        LLMUnavailableError,
                        "Gemini",
                        response.status_code,
                        response.content,
                    )
                async for line in response.aiter_lines():
                    stripped = line.strip()
                    if not stripped or stripped.startswith(":"):
                        continue
                    if stripped.startswith("data:"):
                        stripped = stripped[len("data:") :].strip()
                    if stripped == "[DONE]":
                        break
                    try:
                        decoded: Any = json.loads(stripped)
                    except ValueError as exc:
                        raise LLMUnavailableError(
                            "Gemini returned an invalid SSE event"
                        ) from exc
                    text = _extract_candidate_text(decoded)
                    if text:
                        yield text
        except httpx.HTTPError as exc:
            raise LLMUnavailableError(f"Gemini request failed: {exc}") from exc


class GeminiEmbedding:
    """Gemini embedContent adapter issuing one request per input text."""

    def __init__(
        self,
        *,
        base_url: str = "",
        model: str = DEFAULT_GEMINI_EMBEDDING_MODEL,
        api_key: str = "",
        timeout: float = DEFAULT_EMBEDDING_TIMEOUT,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = normalize_base_url(base_url, DEFAULT_GEMINI_BASE_URL)
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self._transport = transport

    def _url(self) -> str:
        return f"{self.base_url}/models/{self.model}:embedContent"

    def _params(self) -> dict[str, str]:
        key = require_api_key(self.api_key, "Gemini")
        return {"key": key}

    async def _embed_one(
        self, client: httpx.AsyncClient, params: dict[str, str], text: str
    ) -> list[float]:
        payload = {"content": {"parts": [{"text": text}]}}
        try:
            response = await client.post(
                self._url(), params=params, json=payload
            )
        except httpx.HTTPError as exc:
            raise EmbeddingUnavailableError(
                f"Gemini embedding request failed: {exc}"
            ) from exc
        if response.status_code >= 400:
            raise_provider_http_error(
                EmbeddingUnavailableError,
                "Gemini",
                response.status_code,
                response.content,
            )
        try:
            decoded = response.json()
        except ValueError as exc:
            raise EmbeddingUnavailableError(
                "Gemini returned an invalid JSON response"
            ) from exc
        if not isinstance(decoded, dict):
            raise_model_error(
                EmbeddingUnavailableError, "Gemini", "non-object payload"
            )
        embedding = decoded.get("embedding")
        values: object = None
        if isinstance(embedding, dict):
            values = embedding.get("values")
        if not isinstance(values, list) or not values:
            raise_model_error(
                EmbeddingUnavailableError, "Gemini", "missing embedding values"
            )
        floats: list[float] = []
        for value in values:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise_model_error(
                    EmbeddingUnavailableError,
                    "Gemini",
                    "non-numeric embedding value",
                )
            floats.append(float(value))
        return floats

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        params = self._params()
        if not texts:
            return []
        vectors: list[list[float]] = []
        try:
            async with make_client(
                timeout=self.timeout, transport=self._transport
            ) as client:
                for text in texts:
                    vectors.append(await self._embed_one(client, params, text))
        except httpx.HTTPError as exc:
            raise EmbeddingUnavailableError(
                f"Gemini embedding request failed: {exc}"
            ) from exc
        return vectors

    async def embed_query(self, text: str) -> list[float]:
        vectors = await self.embed([text])
        return vectors[0]
