"""Unit tests for ExternalGenealogyService validation and error mapping."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID, uuid4

import pytest

from tree_app.application.dto import (
    ExternalPersonCandidate,
    ExternalSearchResult,
)
from tree_app.application.ports.external_genealogy import ExternalProviderError
from tree_app.application.services.external_genealogy_service import (
    ExternalGenealogyService,
)
from tree_app.domain import FuzzyDate, Gender, NotFoundError, Tree
from tree_app.domain.errors import ValidationError


class _FakeTreeService:
    def __init__(self) -> None:
        self.trees: set[UUID] = set()
        self.calls: list[UUID] = []

    async def get_tree(self, tree_id: UUID) -> Tree:
        self.calls.append(tree_id)
        if tree_id not in self.trees:
            raise NotFoundError("Tree not found", code="not_found")
        from datetime import UTC, datetime

        now = datetime(2026, 1, 1, tzinfo=UTC)
        return Tree(id=tree_id, name="Fake", created_at=now, updated_at=now)


class _RecordingProvider:
    provider_name = "sandbox"

    def __init__(
        self,
        *,
        results: Sequence[ExternalPersonCandidate] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.results = list(results or [])
        self.error = error
        self.calls: list[tuple[str, int]] = []

    async def search(
        self, query: str, *, limit: int = 10
    ) -> list[ExternalPersonCandidate]:
        self.calls.append((query, limit))
        if self.error is not None:
            raise self.error
        return list(self.results)

    async def get_person(
        self, external_id: str
    ) -> ExternalPersonCandidate | None:
        return None


def _candidate() -> ExternalPersonCandidate:
    return ExternalPersonCandidate(
        external_id="sandbox-001",
        provider="sandbox",
        display_name="José Pérez",
        gender=Gender.MALE,
        birth_date=FuzzyDate.parse("1898"),
        death_date=None,
        birth_place="Buenos Aires",
        death_place=None,
        score=0.9,
        source_url="https://sandbox.example/tree/person/sandbox-001",
    )


async def test_service_search_success_normalizes_and_forwards() -> None:
    tree_service = _FakeTreeService()
    tree_id = uuid4()
    tree_service.trees.add(tree_id)
    candidate = _candidate()
    provider = _RecordingProvider(results=[candidate])
    service = ExternalGenealogyService(
        tree_service,  # type: ignore[arg-type]
        {"sandbox": provider},
    )
    result = await service.search(
        tree_id, "  José Pérez  ", provider="  SaNdBoX ", limit=5
    )
    assert isinstance(result, ExternalSearchResult)
    assert result.provider == "sandbox"
    assert result.query == "José Pérez"
    assert result.results == [candidate]
    assert result.warnings == []
    assert provider.calls == [("José Pérez", 5)]
    assert tree_service.calls == [tree_id]


async def test_service_search_empty_results_have_no_warnings() -> None:
    tree_service = _FakeTreeService()
    tree_id = uuid4()
    tree_service.trees.add(tree_id)
    provider = _RecordingProvider(results=[])
    service = ExternalGenealogyService(
        tree_service,  # type: ignore[arg-type]
        lambda name: provider if name == "sandbox" else None,
    )
    result = await service.search(tree_id, "nadie")
    assert result.results == []
    assert result.warnings == []
    assert result.provider == "sandbox"


async def test_service_search_missing_tree_raises_not_found() -> None:
    tree_service = _FakeTreeService()
    provider = _RecordingProvider()
    service = ExternalGenealogyService(
        tree_service,  # type: ignore[arg-type]
        {"sandbox": provider},
    )
    with pytest.raises(NotFoundError) as exc_info:
        await service.search(uuid4(), "Ana")
    assert exc_info.value.code == "not_found"
    assert provider.calls == []


@pytest.mark.parametrize("query", ["", "   ", "\n\t", "x" * 201])
async def test_service_validates_query(query: str) -> None:
    tree_service = _FakeTreeService()
    tree_id = uuid4()
    tree_service.trees.add(tree_id)
    provider = _RecordingProvider()
    service = ExternalGenealogyService(
        tree_service,  # type: ignore[arg-type]
        {"sandbox": provider},
    )
    with pytest.raises(ValidationError) as exc_info:
        await service.search(tree_id, query)
    assert exc_info.value.code == "validation_error"
    assert provider.calls == []


async def test_service_accepts_trimmed_200_char_query() -> None:
    tree_service = _FakeTreeService()
    tree_id = uuid4()
    tree_service.trees.add(tree_id)
    provider = _RecordingProvider()
    service = ExternalGenealogyService(
        tree_service,  # type: ignore[arg-type]
        {"sandbox": provider},
    )
    result = await service.search(tree_id, f"  {'a' * 200}  ")
    assert len(result.query) == 200
    assert provider.calls == [("a" * 200, 10)]


@pytest.mark.parametrize("provider_name", ["unknown", "", "   ", "other"])
async def test_service_unknown_provider_is_validation_error(
    provider_name: str,
) -> None:
    tree_service = _FakeTreeService()
    tree_id = uuid4()
    tree_service.trees.add(tree_id)
    service = ExternalGenealogyService(
        tree_service,  # type: ignore[arg-type]
        {"sandbox": _RecordingProvider()},
    )
    with pytest.raises(ValidationError) as exc_info:
        await service.search(tree_id, "Ana", provider=provider_name)
    assert exc_info.value.code == "unsupported_provider"


async def test_service_without_providers_rejects_any_provider() -> None:
    tree_service = _FakeTreeService()
    tree_id = uuid4()
    tree_service.trees.add(tree_id)
    service = ExternalGenealogyService(tree_service)  # type: ignore[arg-type]
    with pytest.raises(ValidationError) as exc_info:
        await service.search(tree_id, "Ana")
    assert exc_info.value.code == "unsupported_provider"


async def test_service_preserves_provider_error_and_wraps_unknown_errors() -> None:
    tree_service = _FakeTreeService()
    tree_id = uuid4()
    tree_service.trees.add(tree_id)

    configured = ExternalProviderError(
        "No key", code="provider_configuration", status=503
    )
    service = ExternalGenealogyService(
        tree_service,  # type: ignore[arg-type]
        {"sandbox": _RecordingProvider(error=configured)},
    )
    with pytest.raises(ExternalProviderError) as exc_info:
        await service.search(tree_id, "Ana")
    assert exc_info.value is configured
    assert exc_info.value.code == "provider_configuration"

    wrapped_service = ExternalGenealogyService(
        tree_service,  # type: ignore[arg-type]
        {"sandbox": _RecordingProvider(error=RuntimeError("boom"))},
    )
    with pytest.raises(ExternalProviderError) as exc_info:
        await wrapped_service.search(tree_id, "Ana")
    assert exc_info.value.code == "external_provider_unavailable"
    assert exc_info.value.status == 503
    assert isinstance(exc_info.value.__cause__, RuntimeError)


async def test_service_callable_provider_factory_returns_none() -> None:
    tree_service = _FakeTreeService()
    tree_id = uuid4()
    tree_service.trees.add(tree_id)
    calls: list[str] = []

    def factory(name: str) -> _RecordingProvider | None:
        calls.append(name)
        return None

    service = ExternalGenealogyService(
        tree_service,  # type: ignore[arg-type]
        factory,
    )
    with pytest.raises(ValidationError) as exc_info:
        await service.search(tree_id, "Ana", provider="Sandbox")
    assert calls == ["sandbox"]
    assert exc_info.value.code == "unsupported_provider"
