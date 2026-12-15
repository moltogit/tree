"""FamilySearch external genealogy adapter (ACL over configurable endpoints)."""

from __future__ import annotations

from urllib.parse import quote

import httpx

from tree_app.application.dto import ExternalPersonCandidate
from tree_app.application.ports.external_genealogy import ExternalProviderError
from tree_app.infrastructure.external._http import fetch_json
from tree_app.infrastructure.external.acl import normalize_external_search_results

DEFAULT_FAMILYSEARCH_BASE_URL = "https://api.familysearch.org"


class FamilySearchProvider:
    """Functional FamilySearch HTTP adapter with injectable client/transport."""

    provider_name = "familysearch"

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_FAMILYSEARCH_BASE_URL,
        api_key: str = "",
        client: httpx.AsyncClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        self._base_url = base_url.rstrip("/") or DEFAULT_FAMILYSEARCH_BASE_URL
        self._api_key = api_key.strip()
        self._client = client
        self._transport = transport
        self._timeout = timeout

    def _headers(self) -> dict[str, str]:
        if not self._api_key:
            raise ExternalProviderError(
                "FamilySearch API key is not configured",
                code="provider_configuration",
                status=503,
            )
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
        }

    async def search(
        self, query: str, *, limit: int = 10
    ) -> list[ExternalPersonCandidate]:
        headers = self._headers()
        cleaned = query.strip()
        if not cleaned or limit <= 0:
            return []
        _, payload = await fetch_json(
            client=self._client,
            transport=self._transport,
            request_timeout=self._timeout,
            url=f"{self._base_url}/platform/tree/search",
            provider_name=self.provider_name,
            params={"q.name": cleaned, "count": limit},
            headers=headers,
        )
        if payload is None:
            return []
        return normalize_external_search_results(
            self.provider_name, payload, query=cleaned, limit=limit
        )

    async def get_person(
        self, external_id: str
    ) -> ExternalPersonCandidate | None:
        headers = self._headers()
        identifier = external_id.strip()
        if not identifier:
            return None
        _, payload = await fetch_json(
            client=self._client,
            transport=self._transport,
            request_timeout=self._timeout,
            url=(
                f"{self._base_url}/platform/tree/persons/"
                f"{quote(identifier, safe='')}"
            ),
            provider_name=self.provider_name,
            headers=headers,
        )
        if payload is None:
            return None
        results = normalize_external_search_results(
            self.provider_name, payload, limit=1
        )
        return results[0] if results else None


__all__ = ["DEFAULT_FAMILYSEARCH_BASE_URL", "FamilySearchProvider"]
