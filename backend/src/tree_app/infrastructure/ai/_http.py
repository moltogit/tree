"""Shared HTTP helpers for remote AI provider adapters."""

from __future__ import annotations

import json
from typing import Any, NoReturn

import httpx

from tree_app.application.ports.llm import (
    LLMUnavailableError,
    ProviderConfigurationError,
    ProviderError,
)

DEFAULT_LLM_TIMEOUT = 30.0
DEFAULT_EMBEDDING_TIMEOUT = 10.0


def normalize_base_url(value: str, default: str) -> str:
    """Return a trimmed base URL or the provider default when empty."""
    cleaned = value.strip()
    return (cleaned or default).rstrip("/")


def require_api_key(api_key: str, provider: str) -> str:
    """Validate the API key at call time (never at construction/import)."""
    cleaned = api_key.strip()
    if not cleaned:
        raise ProviderConfigurationError(
            f"{provider} API key is not configured"
        )
    return cleaned


def make_client(
    *,
    timeout: float,
    transport: httpx.AsyncBaseTransport | None,
) -> httpx.AsyncClient:
    """Create a per-request client; no connection is opened until a call."""
    return httpx.AsyncClient(timeout=timeout, transport=transport)


def response_error_detail(body: bytes | str) -> str:
    """Extract a compact error detail from an upstream response body."""
    text = (
        body.decode("utf-8", errors="replace")
        if isinstance(body, bytes)
        else body
    )
    text = text.strip()
    if not text:
        return ""
    try:
        decoded = json.loads(text)
    except ValueError:
        return text[:300]
    if isinstance(decoded, dict):
        error = decoded.get("error")
        if isinstance(error, dict):
            message = error.get("message")
            if isinstance(message, str):
                return message[:300]
        if isinstance(error, str):
            return error[:300]
        detail = decoded.get("detail")
        if isinstance(detail, str):
            return detail[:300]
    return text[:300]


def raise_provider_http_error(
    error_type: type[ProviderError],
    provider: str,
    status_code: int,
    body: bytes | str,
) -> NoReturn:
    """Raise a provider error containing status and upstream detail."""
    detail = response_error_detail(body)
    message = f"{provider} request failed with status {status_code}"
    if detail:
        message = f"{message}: {detail}"
    raise error_type(message, status=503)


def extract_message_text(payload: dict[str, Any], provider: str) -> str:
    """Read a string content field, raising when the payload is malformed."""
    message = payload.get("message")
    if isinstance(message, dict):
        content = message.get("content")
        if isinstance(content, str):
            return content
    content = payload.get("response")
    if isinstance(content, str):
        return content
    raise_model_error(
        LLMUnavailableError, provider, "missing message content"
    )


def raise_model_error(
    error_type: type[ProviderError], provider: str, reason: str
) -> NoReturn:
    raise error_type(
        f"{provider} returned an invalid response: {reason}", status=503
    )


def parse_embeddings(
    vectors: object,
    *,
    expected: int,
    provider: str,
    error_type: type[ProviderError],
) -> list[list[float]]:
    """Validate remote embedding matrices and coerce values to floats."""
    if not isinstance(vectors, list) or len(vectors) != expected:
        raise_model_error(error_type, provider, "unexpected embedding count")
    result: list[list[float]] = []
    for vector in vectors:
        if not isinstance(vector, list) or not vector:
            raise_model_error(error_type, provider, "empty embedding vector")
        floats: list[float] = []
        for value in vector:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise_model_error(error_type, provider, "non-numeric embedding value")
            floats.append(float(value))
        result.append(floats)
    return result
