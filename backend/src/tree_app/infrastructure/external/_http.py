"""Shared lazy httpx plumbing for external genealogy HTTP adapters."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

import httpx

from tree_app.application.ports.external_genealogy import ExternalProviderError


@asynccontextmanager
async def provider_client(
    client: httpx.AsyncClient | None,
    *,
    transport: httpx.AsyncBaseTransport | None,
    request_timeout: float,
) -> AsyncIterator[httpx.AsyncClient]:
    """Yield the injected client or a short-lived one, without network at init."""
    if client is not None:
        yield client
        return
    async with httpx.AsyncClient(transport=transport, timeout=request_timeout) as created:
        yield created


async def fetch_json(
    *,
    client: httpx.AsyncClient | None,
    transport: httpx.AsyncBaseTransport | None,
    request_timeout: float,
    url: str,
    provider_name: str,
    params: Mapping[str, str | int] | None = None,
    headers: Mapping[str, str] | None = None,
) -> tuple[int, object | None]:
    """GET JSON from an external provider mapping all failures to port errors."""
    async with provider_client(
        client, transport=transport, request_timeout=request_timeout
    ) as http:
        try:
            response = await http.get(url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise ExternalProviderError(
                f"{provider_name} request failed",
                code="external_provider_unavailable",
                status=503,
            ) from exc
    if response.status_code == 404:
        return 404, None
    if response.status_code < 200 or response.status_code >= 300:
        raise ExternalProviderError(
            f"{provider_name} returned HTTP {response.status_code}",
            code="external_provider_unavailable",
            status=503,
        )
    try:
        payload: object = response.json()
    except ValueError as exc:
        raise ExternalProviderError(
            f"{provider_name} returned invalid JSON",
            code="external_provider_unavailable",
            status=502,
        ) from exc
    return response.status_code, payload
