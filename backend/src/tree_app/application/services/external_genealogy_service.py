"""Application service for searching external genealogy connectors."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from uuid import UUID

from tree_app.application.dto import ExternalSearchResult
from tree_app.application.ports.external_genealogy import (
    ExternalGenealogyPort,
    ExternalProviderError,
)
from tree_app.application.services.graph_service import TreeService
from tree_app.domain.errors import ValidationError

ProviderFactory = Callable[[str], ExternalGenealogyPort | None]
ProviderSource = Mapping[str, ExternalGenealogyPort] | ProviderFactory

MAX_QUERY_LENGTH = 200


class ExternalGenealogyService:
    """Validate requests, resolve a provider and normalize its failures."""

    def __init__(
        self,
        tree_service: TreeService,
        providers: ProviderSource | None = None,
    ) -> None:
        self._tree_service = tree_service
        self._providers: ProviderSource = providers if providers is not None else {}

    def _resolve_provider(self, name: str) -> ExternalGenealogyPort:
        provider = (
            self._providers(name)
            if callable(self._providers)
            else self._providers.get(name)
        )
        if provider is None:
            raise ValidationError(
                f"Unsupported external genealogy provider: {name}",
                code="unsupported_provider",
            )
        return provider

    async def search(
        self,
        tree_id: UUID,
        query: str,
        *,
        provider: str = "sandbox",
        limit: int = 10,
    ) -> ExternalSearchResult:
        cleaned_query = query.strip()
        if not cleaned_query or len(cleaned_query) > MAX_QUERY_LENGTH:
            raise ValidationError(
                "query must be between 1 and 200 characters",
                code="validation_error",
            )
        await self._tree_service.get_tree(tree_id)

        provider_key = provider.strip().lower()
        adapter = self._resolve_provider(provider_key)
        try:
            results = await adapter.search(cleaned_query, limit=limit)
        except ExternalProviderError:
            raise
        except Exception as exc:
            raise ExternalProviderError(
                "External genealogy provider failed",
                code="external_provider_unavailable",
                status=503,
            ) from exc
        return ExternalSearchResult(
            provider=provider_key,
            query=cleaned_query,
            results=results,
            warnings=[],
        )


__all__ = ["ExternalGenealogyService"]
