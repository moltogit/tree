"""Factory and registry for external genealogy providers."""

from __future__ import annotations

from collections.abc import Mapping

import httpx

from tree_app.application.ports.external_genealogy import ExternalGenealogyPort
from tree_app.domain.errors import ValidationError
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.external.familysearch import (
    DEFAULT_FAMILYSEARCH_BASE_URL,
    FamilySearchProvider,
)
from tree_app.infrastructure.external.sandbox import SandboxExternalProvider
from tree_app.infrastructure.external.wikitree import (
    DEFAULT_WIKITREE_BASE_URL,
    WikiTreeProvider,
)

SUPPORTED_PROVIDERS = frozenset({"sandbox", "familysearch", "wikitree"})


def build_external_provider(
    provider: str,
    *,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
) -> ExternalGenealogyPort:
    """Build a known provider adapter; unknown providers are input errors."""
    key = provider.strip().lower()
    if key == "sandbox":
        return SandboxExternalProvider()
    if key == "familysearch":
        return FamilySearchProvider(
            base_url=(
                settings.familysearch_base_url
                if settings is not None
                else DEFAULT_FAMILYSEARCH_BASE_URL
            ),
            api_key=settings.familysearch_api_key if settings is not None else "",
            client=client,
        )
    if key == "wikitree":
        return WikiTreeProvider(
            base_url=(
                settings.wikitree_base_url
                if settings is not None
                else DEFAULT_WIKITREE_BASE_URL
            ),
            api_key=settings.wikitree_api_key if settings is not None else "",
            client=client,
        )
    raise ValidationError(
        f"Unsupported external genealogy provider: {provider}",
        code="unsupported_provider",
    )


def build_default_external_providers(
    settings: Settings,
) -> dict[str, ExternalGenealogyPort]:
    """Register sandbox always and real providers only when configured."""
    providers: dict[str, ExternalGenealogyPort] = {
        "sandbox": SandboxExternalProvider()
    }
    if settings.familysearch_api_key.strip():
        providers["familysearch"] = build_external_provider(
            "familysearch", settings=settings
        )
    if settings.wikitree_api_key.strip():
        providers["wikitree"] = build_external_provider(
            "wikitree", settings=settings
        )
    return providers


class ExternalProviderRegistry:
    """Small name -> adapter registry used by the composition root."""

    def __init__(
        self, providers: Mapping[str, ExternalGenealogyPort] | None = None
    ) -> None:
        self._providers: dict[str, ExternalGenealogyPort] = {}
        if providers is not None:
            for name, provider in providers.items():
                self.register(name, provider)

    @classmethod
    def from_settings(cls, settings: Settings) -> ExternalProviderRegistry:
        return cls(build_default_external_providers(settings))

    def register(self, name: str, provider: ExternalGenealogyPort) -> None:
        key = name.strip().lower()
        if not key:
            raise ValidationError(
                "Provider name must not be empty", code="unsupported_provider"
            )
        self._providers[key] = provider

    def get(self, name: str) -> ExternalGenealogyPort | None:
        return self._providers.get(name.strip().lower())

    def resolve(self, name: str) -> ExternalGenealogyPort:
        provider = self.get(name)
        if provider is None:
            raise ValidationError(
                f"Unsupported external genealogy provider: {name}",
                code="unsupported_provider",
            )
        return provider

    @property
    def providers(self) -> Mapping[str, ExternalGenealogyPort]:
        return dict(self._providers)


__all__ = [
    "SUPPORTED_PROVIDERS",
    "ExternalProviderRegistry",
    "build_default_external_providers",
    "build_external_provider",
]
