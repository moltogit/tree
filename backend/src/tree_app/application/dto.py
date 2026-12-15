"""Application DTOs returned by the graph use cases."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from tree_app.domain.entities.person import Person
from tree_app.domain.entities.tree import Tree
from tree_app.domain.entities.union import Union
from tree_app.domain.security import ShareLink
from tree_app.domain.sources import MediaObject, SourceCitation
from tree_app.domain.value_objects.fuzzy_date import FuzzyDate
from tree_app.domain.value_objects.person_values import Gender


@dataclass(frozen=True, slots=True)
class LinkView:
    """Opaque, deterministic representation of a relationship link."""

    id: str
    tree_id: UUID
    kind: str
    source_person_id: UUID
    target_person_id: UUID
    union_id: UUID | None


@dataclass(frozen=True, slots=True)
class SubgraphView:
    """A slice of a tree ready to be rendered by the canvas."""

    tree: Tree
    persons: list[Person]
    unions: list[Union]
    links: list[LinkView]


@dataclass(frozen=True, slots=True)
class CreateTreeResult:
    tree: Tree
    root_person: Person | None


@dataclass(frozen=True, slots=True)
class QuickCreateResult:
    person: Person
    links: list[LinkView]
    union: Union | None
    undo_token: str


@dataclass(frozen=True, slots=True)
class UpdatePersonResult:
    person: Person
    undo_token: str | None


@dataclass(frozen=True, slots=True)
class DeletePersonResult:
    deleted_person_id: UUID
    undo_token: str


@dataclass(frozen=True, slots=True)
class CreateLinkResult:
    link: LinkView
    union: Union | None
    undo_token: str


@dataclass(frozen=True, slots=True)
class DeleteLinkResult:
    deleted_link_id: str
    undo_token: str


@dataclass(frozen=True, slots=True)
class UndoResult:
    undone: bool
    action: str
    tree_id: UUID


@dataclass(frozen=True, slots=True)
class MergeCandidateResult:
    """One explainable duplicate candidate for the resolution UI."""

    candidate_id: str
    score: float
    reasons: list[str]
    confidence: str
    person_a: Person
    person_b: Person


@dataclass(frozen=True, slots=True)
class MergeOutcome:
    """Atomic merge outcome returned by ``TreeService`` (before snapshots)."""

    primary_person: Person
    secondary_person_id: UUID
    undo_token: str
    moved_links: int


@dataclass(frozen=True, slots=True)
class MergePersonsResult:
    """Full merge result exposed by the resolution service and HTTP."""

    primary_person: Person
    secondary_person_id: UUID
    snapshot_id: UUID | None
    undo_token: str | None
    moved_links: int
    dry_run: bool


@dataclass(frozen=True, slots=True)
class SharedTreeResult:
    """A shared tree view with privacy policy metadata."""

    share: ShareLink
    subgraph: SubgraphView
    redacted_person_ids: list[UUID]
    role: str
    redact_living: bool


@dataclass(frozen=True, slots=True)
class RestoreSnapshotResult:
    """Outcome of atomically restoring a tree from a snapshot."""

    snapshot_id: UUID
    restored_at: datetime
    backup_snapshot_id: UUID | None


@dataclass(frozen=True, slots=True)
class MediaUploadTicketResult:
    """Presigned upload ticket returned to the browser."""

    media_id: UUID
    upload_url: str
    method: Literal["PUT"]
    headers: dict[str, str]
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class MediaContentResult:
    """Downloaded media bytes together with their persisted metadata."""

    media: MediaObject
    content: bytes


@dataclass(frozen=True, slots=True)
class SourceCitationResult:
    """Wrapper kept for callers that prefer explicit result DTOs."""

    source: SourceCitation

@dataclass(frozen=True, slots=True)
class GedcomImportResult:
    """Outcome of a GEDCOM import (with automatic pre-import snapshot)."""

    tree_id: UUID
    imported_persons: int
    imported_unions: int
    snapshot_id: UUID
    warnings: list[str]


@dataclass(frozen=True, slots=True)
class GedcomExportResult:
    """Serialized GEDCOM document ready for download."""

    filename: str
    gedcom: str
    version: str


@dataclass(frozen=True, slots=True)
class ExternalPersonCandidate:
    """One normalized person record returned by an external genealogy provider."""

    external_id: str
    provider: str
    display_name: str
    gender: Gender
    birth_date: FuzzyDate | None
    death_date: FuzzyDate | None
    birth_place: str | None
    death_place: str | None
    score: float
    source_url: str | None


@dataclass(frozen=True, slots=True)
class ExternalSearchResult:
    """Result of querying an external genealogy connector for a tree."""

    provider: str
    query: str
    results: list[ExternalPersonCandidate]
    warnings: list[str]
