"""WikiTree external genealogy adapter (ACL over configurable endpoints)."""

from __future__ import annotations

import httpx

from tree_app.application.dto import ExternalPersonCandidate
from tree_app.application.ports.external_genealogy import ExternalProviderError
from tree_app.infrastructure.external._http import fetch_json
from tree_app.infrastructure.external.acl import normalize_external_search_results

DEFAULT_WIKITREE_BASE_URL = "https://api.wikitree.com"
DEFAULT_WIKITREE_API_PATH = "/api.php"


class WikiTreeProvider:
    """Functional WikiTree HTTP adapter with injectable client/transport."""

    provider_name = "wikitree"

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_WIKITREE_BASE_URL,
        api_key: str = "",
        api_path: str = DEFAULT_WIKITREE_API_PATH,
        client: httpx.AsyncClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        self._base_url = base_url.rstrip("/") or DEFAULT_WIKITREE_BASE_URL
        self._api_key = api_key.strip()
        self._api_path = api_path if api_path.startswith("/") else f"/{api_path}"
        self._client = client
        self._transport = transport
        self._timeout = timeout

    def _require_api_key(self) -> str:
        if not self._api_key:
            raise ExternalProviderError(
                "WikiTree API key is not configured",
                code="provider_configuration",
                status=503,
            )
        return self._api_key

    async def search(
        self, query: str, *, limit: int = 10
    ) -> list[ExternalPersonCandidate]:
        api_key = self._require_api_key()
        cleaned = query.strip()
        if not cleaned or limit <= 0:
            return []
        tokens = cleaned.split()
        first_name = tokens[0]
        last_name = " ".join(tokens[1:]) if len(tokens) > 1 else ""
        params: dict[str, str | int] = {
            "action": "getMatches",
            "firstName": first_name,
            "limit": limit,
            "appId": api_key,
        }
        if last_name:
            params["lastName"] = last_name
        _, payload = await fetch_json(
            client=self._client,
            transport=self._transport,
            request_timeout=self._timeout,
            url=f"{self._base_url}{self._api_path}",
            provider_name=self.provider_name,
            params=params,
            headers={"Accept": "application/json"},
        )
        if payload is None:
            return []
        return normalize_external_search_results(
            self.provider_name, payload, query=cleaned, limit=limit
        )

    async def get_person(
        self, external_id: str
    ) -> ExternalPersonCandidate | None:
        api_key = self._require_api_key()
        identifier = external_id.strip()
        if not identifier:
            return None
        _, payload = await fetch_json(
            client=self._client,
            transport=self._transport,
            request_timeout=self._timeout,
            url=f"{self._base_url}{self._api_path}",
            provider_name=self.provider_name,
            params={
                "action": "getProfile",
                "key": identifier,
                "fields": (
                    "Name,FirstName,LastName,Gender,BirthDate,"
                    "BirthLocation,DeathDate,DeathLocation"
                ),
                "appId": api_key,
            },
            headers={"Accept": "application/json"},
        )
        if payload is None:
            return None
        results = normalize_external_search_results(
            self.provider_name, payload, limit=1
        )
        return results[0] if results else None


__all__ = [
    "DEFAULT_WIKITREE_API_PATH",
    "DEFAULT_WIKITREE_BASE_URL",
    "WikiTreeProvider",
]
