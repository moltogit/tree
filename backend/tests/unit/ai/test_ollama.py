"""Unit tests for Ollama adapters using httpx.MockTransport (no network)."""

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
)
from tree_app.infrastructure.ai.ollama import OllamaEmbedding, OllamaLLM

Handler = Callable[[httpx.Request], httpx.Response]
MESSAGES = [
    ChatMessage(role="system", content="Sys"),
    ChatMessage(role="user", content="Hola"),
]


async def test_ollama_generate_and_default_base_url() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        assert request.url.path == "/api/chat"
        payload = json.loads(request.content)
        assert payload["model"] == "llama3.1"
        assert payload["stream"] is False
        assert payload["messages"] == [
            {"role": "system", "content": "Sys"},
            {"role": "user", "content": "Hola"},
        ]
        assert payload["options"] == {"temperature": 0.5, "num_predict": 123}
        return httpx.Response(200, json={"message": {"content": "Hola mundo"}})

    provider = OllamaLLM(transport=httpx.MockTransport(handler))
    assert isinstance(provider, LLMPort)
    result = await provider.generate(MESSAGES, temperature=0.5, max_tokens=123)
    assert result == "Hola mundo"
    assert captured[0].url.host == "localhost"
    assert captured[0].url.port == 11434


async def test_ollama_generate_response_field_and_errors() -> None:
    def response_shape(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"response": "legacy"})

    provider = OllamaLLM(
        base_url="http://ollama.test/", transport=httpx.MockTransport(response_shape)
    )
    assert await provider.generate(MESSAGES) == "legacy"

    def bad_json(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not-json")

    with pytest.raises(LLMUnavailableError):
        await OllamaLLM(transport=httpx.MockTransport(bad_json)).generate(
            MESSAGES
        )

    def bad_shape(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=["not", "object"])

    with pytest.raises(LLMUnavailableError):
        await OllamaLLM(transport=httpx.MockTransport(bad_shape)).generate(
            MESSAGES
        )

    def missing_content(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"message": {}})

    with pytest.raises(LLMUnavailableError):
        await OllamaLLM(
            transport=httpx.MockTransport(missing_content)
        ).generate(MESSAGES)


async def test_ollama_stream_ndjson_and_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["stream"] is True
        body = (
            '{"message": {"content": "Ho"}, "done": false}\n'
            "\n"
            '{"message": {"content": "la"}, "done": false}\n'
            '{"done": true}\n'
        )
        return httpx.Response(200, content=body.encode("utf-8"))

    provider = OllamaLLM(transport=httpx.MockTransport(handler))
    chunks: list[str] = []
    async for chunk in provider.stream(MESSAGES):
        chunks.append(chunk)
    assert "".join(chunks) == "Hola"

    def error_status(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    with pytest.raises(LLMUnavailableError, match="500"):
        async for _ in OllamaLLM(
            transport=httpx.MockTransport(error_status)
        ).stream(MESSAGES):
            pass

    def bad_line(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"{bad json}\n")

    with pytest.raises(LLMUnavailableError):
        async for _ in OllamaLLM(
            transport=httpx.MockTransport(bad_line)
        ).stream(MESSAGES):
            pass

    def non_dict_line(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"[]\n")

    chunks = []
    async for chunk in OllamaLLM(
        transport=httpx.MockTransport(non_dict_line)
    ).stream(MESSAGES):
        chunks.append(chunk)
    assert chunks == []

    def network_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    transport = httpx.MockTransport(network_error)
    with pytest.raises(LLMUnavailableError):
        await OllamaLLM(transport=transport).generate(MESSAGES)
    with pytest.raises(LLMUnavailableError):
        async for _ in OllamaLLM(transport=transport).stream(MESSAGES):
            pass


async def test_ollama_embeddings_embed_and_errors() -> None:
    calls: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/embed"
        payload = json.loads(request.content)
        assert payload["model"] == "nomic-embed-text"
        calls.append(list(payload["input"]))
        if len(payload["input"]) == 1:
            return httpx.Response(200, json={"embeddings": [[0.1, 0.2]]})
        return httpx.Response(
            200,
            json={"embeddings": [[0.1, 0.2], [0.3, 0.4]]},
        )

    provider = OllamaEmbedding(transport=httpx.MockTransport(handler))
    assert isinstance(provider, EmbeddingPort)
    assert await provider.embed(["uno", "dos"]) == [[0.1, 0.2], [0.3, 0.4]]
    assert await provider.embed_query("uno") == [0.1, 0.2]
    assert calls == [["uno", "dos"], ["uno"]]
    assert await provider.embed([]) == []

    def http_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": {"message": "overloaded"}})

    with pytest.raises(EmbeddingUnavailableError, match="overloaded"):
        await OllamaEmbedding(
            transport=httpx.MockTransport(http_error)
        ).embed(["uno"])

    def bad_json(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"oops")

    with pytest.raises(EmbeddingUnavailableError):
        await OllamaEmbedding(
            transport=httpx.MockTransport(bad_json)
        ).embed(["uno"])

    def bad_shape(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=["oops"])

    with pytest.raises(EmbeddingUnavailableError):
        await OllamaEmbedding(
            transport=httpx.MockTransport(bad_shape)
        ).embed(["uno"])

    def bad_count(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [[0.1]]})

    with pytest.raises(EmbeddingUnavailableError):
        await OllamaEmbedding(
            transport=httpx.MockTransport(bad_count)
        ).embed(["uno", "dos"])

    def empty_vector(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [[]]})

    with pytest.raises(EmbeddingUnavailableError):
        await OllamaEmbedding(
            transport=httpx.MockTransport(empty_vector)
        ).embed(["uno"])

    def bad_value(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [["x"]]})

    with pytest.raises(EmbeddingUnavailableError):
        await OllamaEmbedding(
            transport=httpx.MockTransport(bad_value)
        ).embed(["uno"])

    def network_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(EmbeddingUnavailableError):
        await OllamaEmbedding(
            transport=httpx.MockTransport(network_error)
        ).embed(["uno"])
