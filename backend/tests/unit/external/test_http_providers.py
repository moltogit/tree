"""Unit tests for FamilySearch and WikiTree HTTP adapters (offline)."""

from __future__ import annotations

import httpx
import pytest

from tree_app.application.ports.external_genealogy import ExternalProviderError
from tree_app.infrastructure.external.familysearch import FamilySearchProvider
from tree_app.infrastructure.external.wikitree import WikiTreeProvider


async def test_familysearch_search_maps_response_with_mock_transport() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "FS-1",
                        "name": "José Pérez",
                        "gender": "M",
                        "birthDate": "1898-03-12",
                        "birthPlace": "Buenos Aires",
                        "deathDate": "1975",
                        "deathPlace": "Rosario",
                        "score": 0.9,
                        "url": "https://familysearch.org/FS-1",
                    },
                    {"name": "malformed without id"},
                ]
            },
        )

    provider = FamilySearchProvider(
        base_url="https://fs.test",
        api_key="secret-token",
        transport=httpx.MockTransport(handler),
    )
    results = await provider.search("José Pérez", limit=5)
    assert len(results) == 1
    result = results[0]
    assert result.external_id == "FS-1"
    assert result.provider == "familysearch"
    assert result.display_name == "José Pérez"
    assert result.birth_place == "Buenos Aires"
    assert result.score == 0.9
    assert result.source_url == "https://familysearch.org/FS-1"

    assert len(seen) == 1
    request = seen[0]
    assert request.url.path == "/platform/tree/search"
    assert request.url.params["q.name"] == "José Pérez"
    assert request.url.params["count"] == "5"
    assert request.headers["Authorization"] == "Bearer secret-token"


async def test_familysearch_requires_credentials_and_handles_empty_query() -> None:
    provider = FamilySearchProvider()
    with pytest.raises(ExternalProviderError) as exc_info:
        await provider.search("Ana")
    assert exc_info.value.code == "provider_configuration"
    assert exc_info.value.status == 503

    with pytest.raises(ExternalProviderError) as exc_info:
        await provider.get_person("FS-1")
    assert exc_info.value.code == "provider_configuration"

    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json=[])

    configured = FamilySearchProvider(
        base_url="https://fs.test",
        api_key="token",
        transport=httpx.MockTransport(handler),
    )
    assert await configured.search("   ") == []
    assert await configured.search("Ana", limit=0) == []
    assert await configured.get_person("   ") is None
    assert called is False


async def test_familysearch_get_person_success_and_not_found() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/FS-404"):
            return httpx.Response(404, json={"error": "missing"})
        return httpx.Response(
            200,
            json={
                "person": {
                    "id": "FS 1",
                    "name": "Ana Martínez",
                    "gender": "F",
                    "birthDate": "1910-07",
                }
            },
        )

    provider = FamilySearchProvider(
        base_url="https://fs.test/",
        api_key="token",
        transport=httpx.MockTransport(handler),
    )
    found = await provider.get_person("FS 1")
    assert found is not None
    assert found.external_id == "FS 1"
    assert found.display_name == "Ana Martínez"
    assert found.gender.value == "female"
    assert await provider.get_person("FS-404") is None

    not_found_search = FamilySearchProvider(
        base_url="https://fs.test",
        api_key="token",
        transport=httpx.MockTransport(lambda _: httpx.Response(404)),
    )
    assert await not_found_search.search("missing") == []


async def test_familysearch_maps_transport_and_payload_errors() -> None:
    def fail_status(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    provider = FamilySearchProvider(
        base_url="https://fs.test",
        api_key="token",
        transport=httpx.MockTransport(fail_status),
    )
    with pytest.raises(ExternalProviderError) as exc_info:
        await provider.search("Ana")
    assert exc_info.value.code == "external_provider_unavailable"
    assert exc_info.value.status == 503

    def invalid_json(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not-json")

    invalid = FamilySearchProvider(
        base_url="https://fs.test",
        api_key="token",
        transport=httpx.MockTransport(invalid_json),
    )
    with pytest.raises(ExternalProviderError) as exc_info:
        await invalid.search("Ana")
    assert exc_info.value.status == 502

    def connect_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    offline = FamilySearchProvider(
        base_url="https://fs.test",
        api_key="token",
        transport=httpx.MockTransport(connect_error),
    )
    with pytest.raises(ExternalProviderError) as exc_info:
        await offline.search("Ana")
    assert exc_info.value.code == "external_provider_unavailable"
    assert exc_info.value.status == 503


async def test_wikitree_search_uses_injected_client_and_params() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json=[
                {
                    "status": 0,
                    "matches": [
                        {
                            "Profile": "Smith-1",
                            "Name": "José Pérez",
                            "Gender": "M",
                            "BirthDate": "1898-03-12",
                            "BirthLocation": "Madrid",
                            "DeathDate": "1975",
                            "DeathLocation": "Rosario",
                            "Score": "0.8",
                            "Page": "https://wikitree.com/wiki/Smith-1",
                        }
                    ],
                }
            ],
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        provider = WikiTreeProvider(
            base_url="https://wt.test/",
            api_key="wt-key",
            api_path="custom.php",
            client=client,
        )
        results = await provider.search("José Pérez", limit=3)
    assert len(results) == 1
    result = results[0]
    assert result.external_id == "Smith-1"
    assert result.provider == "wikitree"
    assert result.display_name == "José Pérez"
    assert result.birth_place == "Madrid"
    assert result.death_place == "Rosario"
    assert result.score == 0.8
    assert result.source_url == "https://wikitree.com/wiki/Smith-1"

    request = seen[0]
    assert request.url.path == "/custom.php"
    assert request.url.params["action"] == "getMatches"
    assert request.url.params["firstName"] == "José"
    assert request.url.params["lastName"] == "Pérez"
    assert request.url.params["limit"] == "3"
    assert request.url.params["appId"] == "wt-key"


async def test_wikitree_requires_credentials_and_handles_empty_query() -> None:
    provider = WikiTreeProvider()
    with pytest.raises(ExternalProviderError) as exc_info:
        await provider.search("Ana")
    assert exc_info.value.code == "provider_configuration"
    with pytest.raises(ExternalProviderError) as exc_info:
        await provider.get_person("Smith-1")
    assert exc_info.value.code == "provider_configuration"

    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json=[])

    configured = WikiTreeProvider(
        base_url="https://wt.test",
        api_key="key",
        transport=httpx.MockTransport(handler),
    )
    assert await configured.search("   ") == []
    assert await configured.search("Ana", limit=0) == []
    assert await configured.get_person("") is None
    assert called is False


async def test_wikitree_get_person_success_not_found_and_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        action = request.url.params["action"]
        if action == "getProfile" and request.url.params["key"] == "Missing-1":
            return httpx.Response(404)
        if action == "getProfile" and request.url.params["key"] == "Broken-1":
            return httpx.Response(503)
        return httpx.Response(
            200,
            json={
                "profile": {
                    "Id": 100,
                    "Name": "Ana Martínez",
                    "Gender": "F",
                    "BirthDate": "1910-07",
                    "BirthLocation": "Valencia",
                }
            },
        )

    provider = WikiTreeProvider(
        base_url="https://wt.test",
        api_key="key",
        transport=httpx.MockTransport(handler),
    )
    found = await provider.get_person("Martinez-1")
    assert found is not None
    assert found.external_id == "100"
    assert found.display_name == "Ana Martínez"
    assert found.gender.value == "female"
    assert await provider.get_person("Missing-1") is None
    with pytest.raises(ExternalProviderError) as exc_info:
        await provider.get_person("Broken-1")
    assert exc_info.value.status == 503
    assert exc_info.value.code == "external_provider_unavailable"

    not_found = WikiTreeProvider(
        base_url="https://wt.test",
        api_key="key",
        transport=httpx.MockTransport(lambda _: httpx.Response(404)),
    )
    assert await not_found.search("Ana") == []
