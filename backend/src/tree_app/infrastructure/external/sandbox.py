"""Deterministic offline sandbox provider for external genealogy search."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from tree_app.application.dto import ExternalPersonCandidate
from tree_app.domain.resolution.normalization import normalize_name
from tree_app.infrastructure.external.acl import normalize_external_payload

_SANDBOX_RECORDS: tuple[dict[str, object], ...] = (
    {
        "external_id": "sandbox-001",
        "display_name": "José Pérez",
        "gender": "M",
        "birth_date": "1898-03-12",
        "death_date": "1975",
        "birth_place": "Buenos Aires",
        "death_place": "Rosario",
        "source_url": "https://sandbox.example/tree/person/sandbox-001",
    },
    {
        "external_id": "sandbox-002",
        "display_name": "María García",
        "gender": "F",
        "birth_date": "ABT 1902",
        "death_date": "1985",
        "birth_place": "Córdoba",
        "death_place": "Córdoba",
        "source_url": "https://sandbox.example/tree/person/sandbox-002",
    },
    {
        "external_id": "sandbox-003",
        "display_name": "Juan Carlos Rodríguez",
        "gender": "male",
        "birth_date": "1895",
        "death_date": "BET 1970 AND 1972",
        "birth_place": "Sevilla",
        "death_place": "Madrid",
        "source_url": "https://sandbox.example/tree/person/sandbox-003",
    },
    {
        "external_id": "sandbox-004",
        "display_name": "Ana Martínez",
        "gender": "F",
        "birth_date": "1910-07",
        "death_date": "1999",
        "birth_place": "Valencia",
        "death_place": "Valencia",
        "source_url": "https://sandbox.example/tree/person/sandbox-004",
    },
    {
        "external_id": "sandbox-005",
        "display_name": "Pedro Sánchez",
        "gender": "M",
        "birth_date": "1905-11-23",
        "death_date": "BEF 1980",
        "birth_place": "Rosario",
        "death_place": "Rosario",
        "source_url": "https://sandbox.example/tree/person/sandbox-005",
    },
    {
        "external_id": "sandbox-006",
        "display_name": "Sofía Fernández",
        "gender": "female",
        "birth_date": "1915-02-14",
        "death_date": "2004",
        "birth_place": "Santa Fe",
        "death_place": "Santa Fe",
        "source_url": "https://sandbox.example/tree/person/sandbox-006",
    },
    {
        "external_id": "sandbox-007",
        "display_name": "Miguel Ángel Torres",
        "gender": "M",
        "birth_date": "1908",
        "death_date": "1988",
        "birth_place": "Córdoba",
        "death_place": "Buenos Aires",
        "source_url": "https://sandbox.example/tree/person/sandbox-007",
    },
    {
        "external_id": "sandbox-008",
        "display_name": "Rosa Gómez",
        "gender": "F",
        "birth_date": "1920-05",
        "death_date": None,
        "birth_place": "Madrid",
        "death_place": None,
        "source_url": "https://sandbox.example/tree/person/sandbox-008",
    },
    {
        "external_id": "sandbox-009",
        "display_name": "Carmen Díaz",
        "gender": "unknown",
        "birth_date": "1899",
        "death_date": "1979",
        "birth_place": "Sevilla",
        "death_place": "Sevilla",
        "source_url": "https://sandbox.example/tree/person/sandbox-009",
    },
    {
        "external_id": "sandbox-010",
        "display_name": "Luis Alberto Ramírez",
        "gender": "M",
        "birth_date": "1925-08-30",
        "death_date": "2011",
        "birth_place": "Buenos Aires",
        "death_place": "La Plata",
        "source_url": "https://sandbox.example/tree/person/sandbox-010",
    },
)


class SandboxExternalProvider:
    """Offline, deterministic external provider backed by a small seed dataset."""

    provider_name = "sandbox"

    def __init__(
        self,
        records: Sequence[Mapping[str, object]] | None = None,
    ) -> None:
        source = records if records is not None else _SANDBOX_RECORDS
        self._records: tuple[dict[str, object], ...] = tuple(
            dict(record) for record in source
        )

    async def search(
        self, query: str, *, limit: int = 10
    ) -> list[ExternalPersonCandidate]:
        if not isinstance(query, str) or limit <= 0:
            return []
        normalized = normalize_name(query)
        if not normalized:
            return []
        scored: list[ExternalPersonCandidate] = []
        for raw in self._records:
            candidate = normalize_external_payload(
                self.provider_name, raw, query=query
            )
            if candidate.score <= 0.0:
                continue
            scored.append(candidate)
        scored.sort(key=lambda item: (-item.score, item.external_id))
        return scored[:limit]

    async def get_person(
        self, external_id: str
    ) -> ExternalPersonCandidate | None:
        if not isinstance(external_id, str):
            return None
        needle = external_id.strip()
        if not needle:
            return None
        for raw in self._records:
            candidate = normalize_external_payload(self.provider_name, raw)
            if candidate.external_id == needle:
                return replace(candidate, score=1.0)
        return None


__all__ = ["SandboxExternalProvider"]
