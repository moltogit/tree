"""Port and error hierarchy for external genealogy connectors."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from tree_app.application.dto import ExternalPersonCandidate


class ExternalProviderError(Exception):
    """An external genealogy provider is misconfigured, unavailable or invalid."""

    default_code = "external_provider_unavailable"
    default_status = 503
    code: str
    status: int
    message: str

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status: int | None = None,
    ) -> None:
        self.message = message
        self.code = code if code is not None else self.default_code
        self.status = status if status is not None else self.default_status
        super().__init__(message)


@runtime_checkable
class ExternalGenealogyPort(Protocol):
    """Anti-corruption boundary implemented by external genealogy adapters."""

    provider_name: str

    async def search(
        self, query: str, *, limit: int = 10
    ) -> list[ExternalPersonCandidate]: ...

    async def get_person(
        self, external_id: str
    ) -> ExternalPersonCandidate | None: ...


__all__ = [
    "ExternalGenealogyPort",
    "ExternalPersonCandidate",
    "ExternalProviderError",
]
