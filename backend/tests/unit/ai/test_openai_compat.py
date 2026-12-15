"""Unit tests for OpenAI-compatible adapters with httpx.MockTransport."""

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
from tree_app.infrastructure.ai.openai_compat import (
    OpenAICompatibleEmbedding,
    OpenAICompatibleLLM,
)

Handler = Callable[[httpx.Request], httpx.Response]
MESSAGES = [
    ChatMessage(role="system", content="Sys"),
    ChatMessage(role="user", content="Hola"),
]


async def test_openai_generate_sends_bearer_and_parses_choice() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer secret-key"
        payload = json.loads(request.content)
        assert payload["model"] == "gpt-test"
        assert payload["stream"] is False
        assert payload["temperature"] == 0.4
        assert payload["max_tokens"] == 50
        assert payload["messages"] == [
            {"role": "system", "content": "Sys"},
            {"role": "user", "content": "Hola"},
        ]
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Respuesta"}}]},
        )

    provider = OpenAICompatibleLLM(
        base_url="https://api.example.test/v1/",
        model="gpt-test",
        api_key="secret-key",
        transport=httpx.MockTransport(handler),
    )
    assert isinstance(provider, LLMPort)
    result = await provider.generate(MESSAGES, temperature=0.4, max_tokens=50)
    assert result == "Respuesta"
    assert len(seen) == 1

    default_provider = OpenAICompatibleLLM(
        api_key="k",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={"choices": [{"message": {"content": "D"}}]},
            )
        ),
    )
    assert await default_provider.generate(MESSAGES) == "D"
    assert default_provider.base_url == "https://api.openai.com/v1"


async def test_openai_missing_key_raises_at_call_time() -> None:
    provider = OpenAICompatibleLLM()
    assert provider.base_url == "https://api.openai.com/v1"
    with pytest.raises(ProviderConfigurationError) as exc_info:
        await provider.generate(MESSAGES)
    assert exc_info.value.code == "provider_unavailable"
    assert exc_info.value.status == 503
    with pytest.raises(ProviderConfigurationError):
        async for _ in provider.stream(MESSAGES):
            pass
    with pytest.raises(ProviderConfigurationError):
        await OpenAICompatibleEmbedding().embed(["x"])


async def test_openai_stream_sse_and_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["stream"] is True
        body = (
            ": keepalive\n"
            "data: {\"choices\": [{\"delta\": {\"content\": \"Ho\"}}]}\n\n"
            "data: {\"choices\": [{\"delta\": {}}]}\n\n"
            "data: {\"choices\": [{\"message\": {\"content\": \"la\"}}]}\n\n"
            "data: [DONE]\n\n"
        )
        return httpx.Response(200, content=body.encode("utf-8"))

    provider = OpenAICompatibleLLM(
        api_key="k", transport=httpx.MockTransport(handler)
    )
    chunks = [chunk async for chunk in provider.stream(MESSAGES)]
    assert "".join(chunks) == "Hola"

    def error_status(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "slow down"}})

    with pytest.raises(LLMUnavailableError, match="slow down"):
        async for _ in OpenAICompatibleLLM(
            api_key="k", transport=httpx.MockTransport(error_status)
        ).stream(MESSAGES):
            pass

    def http_error_generate(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="upstream failed")

    with pytest.raises(LLMUnavailableError, match="500"):
        await OpenAICompatibleLLM(
            api_key="k", transport=httpx.MockTransport(http_error_generate)
        ).generate(MESSAGES)

    def bad_json(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"oops")

    with pytest.raises(LLMUnavailableError):
        await OpenAICompatibleLLM(
            api_key="k", transport=httpx.MockTransport(bad_json)
        ).generate(MESSAGES)

    def bad_shape(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": []})

    with pytest.raises(LLMUnavailableError):
        await OpenAICompatibleLLM(
            api_key="k", transport=httpx.MockTransport(bad_shape)
        ).generate(MESSAGES)

    def bad_choice(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": ["bad"]})

    with pytest.raises(LLMUnavailableError):
        await OpenAICompatibleLLM(
            api_key="k", transport=httpx.MockTransport(bad_choice)
        ).generate(MESSAGES)

    def bad_message(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {}}]})

    with pytest.raises(LLMUnavailableError):
        await OpenAICompatibleLLM(
            api_key="k", transport=httpx.MockTransport(bad_message)
        ).generate(MESSAGES)

    def bad_sse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"data: not-json\n\n")

    with pytest.raises(LLMUnavailableError):
        async for _ in OpenAICompatibleLLM(
            api_key="k", transport=httpx.MockTransport(bad_sse)
        ).stream(MESSAGES):
            pass

    def network_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    transport = httpx.MockTransport(network_error)
    with pytest.raises(LLMUnavailableError):
        await OpenAICompatibleLLM(api_key="k", transport=transport).generate(
            MESSAGES
        )
    with pytest.raises(LLMUnavailableError):
        async for _ in OpenAICompatibleLLM(
            api_key="k", transport=transport
        ).stream(MESSAGES):
            pass


async def test_openai_embeddings_order_and_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/embeddings"
        assert request.headers["authorization"] == "Bearer key"
        payload = json.loads(request.content)
        assert payload["model"] == "text-test"
        assert payload["input"] == ["uno", "dos"]
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": [0.3, 0.4]},
                    {"index": 0, "embedding": [0.1, 0.2]},
                ]
            },
        )

    provider = OpenAICompatibleEmbedding(
        model="text-test",
        api_key="key",
        transport=httpx.MockTransport(handler),
    )
    assert isinstance(provider, EmbeddingPort)
    assert await provider.embed(["uno", "dos"]) == [[0.1, 0.2], [0.3, 0.4]]
    assert await provider.embed([]) == []

    def single(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"data": [{"index": 0, "embedding": [1, 2]}]}
        )

    query_provider = OpenAICompatibleEmbedding(
        api_key="key", transport=httpx.MockTransport(single)
    )
    assert await query_provider.embed_query("q") == [1.0, 2.0]

    def http_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "bad key"}})

    with pytest.raises(EmbeddingUnavailableError, match="bad key"):
        await OpenAICompatibleEmbedding(
            api_key="key", transport=httpx.MockTransport(http_error)
        ).embed(["uno"])

    def bad_json(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"nope")

    with pytest.raises(EmbeddingUnavailableError):
        await OpenAICompatibleEmbedding(
            api_key="key", transport=httpx.MockTransport(bad_json)
        ).embed(["uno"])

    def bad_shape(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[])

    with pytest.raises(EmbeddingUnavailableError):
        await OpenAICompatibleEmbedding(
            api_key="key", transport=httpx.MockTransport(bad_shape)
        ).embed(["uno"])

    def bad_data(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": "nope"})

    with pytest.raises(EmbeddingUnavailableError):
        await OpenAICompatibleEmbedding(
            api_key="key", transport=httpx.MockTransport(bad_data)
        ).embed(["uno"])

    def bad_item(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": ["nope"]})

    with pytest.raises(EmbeddingUnavailableError):
        await OpenAICompatibleEmbedding(
            api_key="key", transport=httpx.MockTransport(bad_item)
        ).embed(["uno"])

    def short_data(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"data": [{"index": 0, "embedding": [0.1]}]}
        )

    with pytest.raises(EmbeddingUnavailableError):
        await OpenAICompatibleEmbedding(
            api_key="key", transport=httpx.MockTransport(short_data)
        ).embed(["uno", "dos"])

    def network_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(EmbeddingUnavailableError):
        await OpenAICompatibleEmbedding(
            api_key="key", transport=httpx.MockTransport(network_error)
        ).embed(["uno"])
