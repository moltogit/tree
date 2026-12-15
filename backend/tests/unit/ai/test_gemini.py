"""Unit tests for Gemini adapters using httpx.MockTransport (no network)."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from tree_app.application.ports.embedding import EmbeddingPort
from tree_app.application.ports.llm import (
    ChatMessage,
    EmbeddingUnavailableError,
    LLMPort,
    LLMUnavailableError,
    ProviderConfigurationError,
)
from tree_app.infrastructure.ai.gemini import GeminiEmbedding, GeminiLLM

Handler = Callable[[httpx.Request], httpx.Response]
MESSAGES = [
    ChatMessage(role="system", content="Sys A"),
    ChatMessage(role="system", content="Sys B"),
    ChatMessage(role="user", content="Hola"),
    ChatMessage(role="assistant", content="Previo"),
]


async def test_gemini_generate_payload_and_response() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.url.path == "/v1beta/models/gemini-test:generateContent"
        assert request.url.params["key"] == "secret"
        payload = json.loads(request.content)
        assert payload["systemInstruction"] == {"parts": [{"text": "Sys A\n\nSys B"}]}
        assert payload["contents"] == [
            {"role": "user", "parts": [{"text": "Hola"}]},
            {"role": "model", "parts": [{"text": "Previo"}]},
        ]
        assert payload["generationConfig"] == {
            "temperature": 0.3,
            "maxOutputTokens": 77,
        }
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": "Hola "}, {"text": "Gemini"}]}}
                ]
            },
        )

    provider = GeminiLLM(
        base_url="https://gemini.example.test/v1beta/",
        model="gemini-test",
        api_key="secret",
        transport=httpx.MockTransport(handler),
    )
    assert isinstance(provider, LLMPort)
    result = await provider.generate(MESSAGES, temperature=0.3, max_tokens=77)
    assert result == "Hola Gemini"
    assert len(seen) == 1


async def test_gemini_defaults_and_missing_key() -> None:
    provider = GeminiLLM()
    assert (
        provider.base_url
        == "https://generativelanguage.googleapis.com/v1beta"
    )
    with pytest.raises(ProviderConfigurationError):
        await provider.generate(MESSAGES)
    with pytest.raises(ProviderConfigurationError):
        async for _ in provider.stream(MESSAGES):
            pass
    with pytest.raises(ProviderConfigurationError):
        await GeminiEmbedding().embed(["uno"])


async def test_gemini_stream_sse_and_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1beta/models/gemini-test:streamGenerateContent"
        assert request.url.params["alt"] == "sse"
        assert request.url.params["key"] == "secret"
        body = (
            'data: {"candidates":[{"content":{"parts":[{"text":"Ho"}]}}]}\n\n'
            'data: {"candidates":[{"content":{"parts":[{"text":"la"}]}}]}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(200, content=body.encode("utf-8"))

    provider = GeminiLLM(
        model="gemini-test",
        api_key="secret",
        transport=httpx.MockTransport(handler),
    )
    chunks = [chunk async for chunk in provider.stream(MESSAGES)]
    assert "".join(chunks) == "Hola"

    def error_status(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": {"message": "boom"}})

    with pytest.raises(LLMUnavailableError, match="boom"):
        async for _ in GeminiLLM(
            api_key="secret", transport=httpx.MockTransport(error_status)
        ).stream(MESSAGES):
            pass

    def http_error_generate(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": "denied"})

    with pytest.raises(LLMUnavailableError, match="denied"):
        await GeminiLLM(
            api_key="secret",
            transport=httpx.MockTransport(http_error_generate),
        ).generate(MESSAGES)

    def bad_json(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"oops")

    with pytest.raises(LLMUnavailableError):
        await GeminiLLM(
            api_key="secret", transport=httpx.MockTransport(bad_json)
        ).generate(MESSAGES)

    def missing_text(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"candidates": []})

    with pytest.raises(LLMUnavailableError):
        await GeminiLLM(
            api_key="secret", transport=httpx.MockTransport(missing_text)
        ).generate(MESSAGES)

    def bad_sse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"data: nope\n\n")

    with pytest.raises(LLMUnavailableError):
        async for _ in GeminiLLM(
            api_key="secret", transport=httpx.MockTransport(bad_sse)
        ).stream(MESSAGES):
            pass

    def network_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    transport = httpx.MockTransport(network_error)
    with pytest.raises(LLMUnavailableError):
        await GeminiLLM(api_key="secret", transport=transport).generate(MESSAGES)
    with pytest.raises(LLMUnavailableError):
        async for _ in GeminiLLM(api_key="secret", transport=transport).stream(
            MESSAGES
        ):
            pass


async def test_gemini_embeddings_and_errors() -> None:
    texts_seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1beta/models/gemini-embed:embedContent"
        assert request.url.params["key"] == "secret"
        payload = json.loads(request.content)
        text = payload["content"]["parts"][0]["text"]
        texts_seen.append(text)
        value = 0.1 if text == "uno" else 0.2
        return httpx.Response(
            200, json={"embedding": {"values": [value, 0.5]}}
        )

    provider = GeminiEmbedding(
        model="gemini-embed",
        api_key="secret",
        transport=httpx.MockTransport(handler),
    )
    assert isinstance(provider, EmbeddingPort)
    assert await provider.embed(["uno", "dos"]) == [
        [0.1, 0.5],
        [0.2, 0.5],
    ]
    assert texts_seen == ["uno", "dos"]
    assert await provider.embed_query("uno") == [0.1, 0.5]
    assert await provider.embed([]) == []

    def http_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": {"message": "embed boom"}})

    with pytest.raises(EmbeddingUnavailableError, match="embed boom"):
        await GeminiEmbedding(
            api_key="secret", transport=httpx.MockTransport(http_error)
        ).embed(["uno"])

    def bad_json(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"oops")

    with pytest.raises(EmbeddingUnavailableError):
        await GeminiEmbedding(
            api_key="secret", transport=httpx.MockTransport(bad_json)
        ).embed(["uno"])

    def bad_shape(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[])

    with pytest.raises(EmbeddingUnavailableError):
        await GeminiEmbedding(
            api_key="secret", transport=httpx.MockTransport(bad_shape)
        ).embed(["uno"])

    def missing_values(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embedding": {}})

    with pytest.raises(EmbeddingUnavailableError):
        await GeminiEmbedding(
            api_key="secret", transport=httpx.MockTransport(missing_values)
        ).embed(["uno"])

    def bad_value(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"embedding": {"values": ["x"]}}
        )

    with pytest.raises(EmbeddingUnavailableError):
        await GeminiEmbedding(
            api_key="secret", transport=httpx.MockTransport(bad_value)
        ).embed(["uno"])

    def network_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(EmbeddingUnavailableError):
        await GeminiEmbedding(
            api_key="secret", transport=httpx.MockTransport(network_error)
        ).embed(["uno"])
