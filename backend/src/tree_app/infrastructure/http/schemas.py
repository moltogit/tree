"""HTTP schemas aligned with contracts/openapi.yaml (contract v1)."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from tree_app import SERVICE_NAME, __version__
from tree_app.domain.value_objects.readiness import CheckState, ReadinessState


class HealthResponse(BaseModel):
    """HealthResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"
    service: str = SERVICE_NAME
    version: str = __version__


class ReadyResponse(BaseModel):
    """ReadyResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    status: ReadinessState
    checks: dict[str, CheckState]


class ProblemDetails(BaseModel):
    """RFC 7807/9457 problem details."""

    type: str
    title: str
    status: int = Field(ge=400, le=599)
    detail: str | None = None
    instance: str | None = None
    code: str | None = None
    errors: list[dict[str, Any]] | None = None


class Point(BaseModel):
    """Point contract schema."""

    model_config = ConfigDict(extra="forbid")

    x: float
    y: float


class FuzzyDateQualifier(StrEnum):
    """FuzzyDate qualifier values."""

    EXACT = "exact"
    ABOUT = "about"
    BEFORE = "before"
    AFTER = "after"
    BETWEEN = "between"
    UNKNOWN = "unknown"


class FuzzyDatePrecision(StrEnum):
    """FuzzyDate precision values."""

    YEAR = "year"
    MONTH = "month"
    DAY = "day"
    UNKNOWN = "unknown"


class FuzzyDate(BaseModel):
    """FuzzyDate contract schema."""

    model_config = ConfigDict(extra="forbid")

    raw: str = Field(min_length=1, max_length=120)
    qualifier: FuzzyDateQualifier = FuzzyDateQualifier.EXACT
    precision: FuzzyDatePrecision = FuzzyDatePrecision.YEAR
    year: int | None = None
    month: int | None = Field(default=None, ge=1, le=12)
    day: int | None = Field(default=None, ge=1, le=31)
    end_year: int | None = None
    end_month: int | None = Field(default=None, ge=1, le=12)
    end_day: int | None = Field(default=None, ge=1, le=31)


class Gender(StrEnum):
    """Gender contract schema values."""

    UNKNOWN = "unknown"
    MALE = "male"
    FEMALE = "female"
    OTHER = "other"


class Tree(BaseModel):
    """Tree contract schema."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    name: str = Field(min_length=1, max_length=200)
    created_at: datetime
    updated_at: datetime


class TreeListResponse(BaseModel):
    """TreeListResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    trees: list[Tree]


class CreateTreeRequest(BaseModel):
    """CreateTreeRequest contract schema."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(default="Mi árbol", min_length=1, max_length=200)
    create_root_person: bool = True


class CreateTreeResponse(BaseModel):
    """CreateTreeResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    tree: Tree
    root_person: Person | None


class UpdateTreeRequest(BaseModel):
    """UpdateTreeRequest contract schema."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)


class Person(BaseModel):
    """Person contract schema."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    tree_id: UUID
    display_name: str = Field(min_length=1, max_length=200)
    gender: Gender
    birth_date: FuzzyDate | None
    death_date: FuzzyDate | None
    birth_place: str | None = Field(max_length=200)
    death_place: str | None = Field(max_length=200)
    notes: str | None = Field(max_length=10000)
    position: Point | None
    is_living: bool
    created_at: datetime
    updated_at: datetime


class Union(BaseModel):
    """Union contract schema."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    tree_id: UUID
    partners: list[UUID] = Field(max_length=2)
    children: list[UUID]
    created_at: datetime
    updated_at: datetime


class LinkKind(StrEnum):
    """Link kind contract values."""

    PARTNER = "partner"
    PARENT_CHILD = "parent_child"


class Link(BaseModel):
    """Link contract schema."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=512)
    tree_id: UUID
    kind: LinkKind
    source_person_id: UUID
    target_person_id: UUID
    union_id: UUID | None


class SubgraphResponse(BaseModel):
    """SubgraphResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    tree: Tree
    persons: list[Person]
    unions: list[Union]
    links: list[Link]


class RelationKind(StrEnum):
    """Quick-create relation kinds."""

    PARENT = "parent"
    PARTNER = "partner"
    CHILD = "child"


class QuickCreatePersonRequest(BaseModel):
    """QuickCreatePersonRequest contract schema."""

    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(default="", max_length=200)
    position: Point | None = None
    relative_to_person_id: UUID | None = None
    relation_kind: RelationKind | None = None

    @model_validator(mode="after")
    def _relation_kind_required_with_relative(self) -> QuickCreatePersonRequest:
        if self.relative_to_person_id is not None and self.relation_kind is None:
            raise ValueError("relation_kind is required when relative_to_person_id is set")
        return self


class QuickCreatePersonResponse(BaseModel):
    """QuickCreatePersonResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    person: Person
    links: list[Link]
    union: Union | None
    undo_token: str = Field(min_length=1)


class UpdatePersonRequest(BaseModel):
    """UpdatePersonRequest contract schema (partial PATCH payload)."""

    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    gender: Gender | None = None
    birth_date: FuzzyDate | None = None
    death_date: FuzzyDate | None = None
    birth_place: str | None = Field(default=None, max_length=200)
    death_place: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=10000)
    position: Point | None = None

    @model_validator(mode="after")
    def _reject_null_for_non_nullable_fields(self) -> UpdatePersonRequest:
        fields_set = self.model_fields_set
        if "display_name" in fields_set and self.display_name is None:
            raise ValueError("display_name must not be null")
        if "gender" in fields_set and self.gender is None:
            raise ValueError("gender must not be null")
        return self


class UpdatePersonResponse(BaseModel):
    """UpdatePersonResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    person: Person
    undo_token: str | None


class DeletePersonResponse(BaseModel):
    """DeletePersonResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    deleted_person_id: UUID
    undo_token: str


class CreateLinkRequest(BaseModel):
    """CreateLinkRequest contract schema."""

    model_config = ConfigDict(extra="forbid")

    kind: LinkKind
    person_id: UUID
    other_person_id: UUID


class CreateLinkResponse(BaseModel):
    """CreateLinkResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    link: Link
    union: Union | None
    undo_token: str


class DeleteLinkResponse(BaseModel):
    """DeleteLinkResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    deleted_link_id: str
    undo_token: str


class UndoAction(StrEnum):
    """Undo action contract values."""

    QUICK_CREATE = "quick_create"
    UPDATE_PERSON = "update_person"
    DELETE_PERSON = "delete_person"
    CREATE_LINK = "create_link"
    DELETE_LINK = "delete_link"
    MERGE_PERSONS = "merge_persons"


class UndoResponse(BaseModel):
    """UndoResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    undone: bool
    action: UndoAction
    tree_id: UUID


class ShareRole(StrEnum):
    """Share link capability role."""

    VIEWER = "viewer"
    EDITOR = "editor"


class ShareLink(BaseModel):
    """ShareLink contract schema (share-link with ready-to-copy URL)."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    tree_id: UUID
    role: ShareRole
    redact_living: bool
    token: str
    url: str
    created_at: datetime
    expires_at: datetime | None
    revoked_at: datetime | None


class CreateShareLinkRequest(BaseModel):
    """CreateShareLinkRequest contract schema (secure defaults)."""

    model_config = ConfigDict(extra="forbid")

    role: ShareRole = ShareRole.VIEWER
    redact_living: bool = True
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class CreateShareLinkResponse(BaseModel):
    """CreateShareLinkResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    share: ShareLink


class ShareListResponse(BaseModel):
    """ShareListResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    shares: list[ShareLink]


class SharedPrivacyPolicy(BaseModel):
    """SharedPrivacyPolicy contract schema."""

    model_config = ConfigDict(extra="forbid")

    redact_living: bool


class SharedTreeResponse(BaseModel):
    """SharedTreeResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    tree: Tree
    persons: list[Person]
    unions: list[Union]
    links: list[Link]
    role: ShareRole
    redacted_person_ids: list[UUID]
    policy: SharedPrivacyPolicy


class Snapshot(BaseModel):
    """Snapshot contract schema."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    tree_id: UUID
    label: str | None
    reason: str | None
    created_at: datetime
    person_count: int = Field(ge=0)
    union_count: int = Field(ge=0)


class CreateSnapshotRequest(BaseModel):
    """CreateSnapshotRequest contract schema."""

    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, max_length=200)
    reason: str | None = Field(default=None, max_length=200)


class SnapshotListResponse(BaseModel):
    """SnapshotListResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    snapshots: list[Snapshot]


class RestoreSnapshotResponse(BaseModel):
    """RestoreSnapshotResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    snapshot_id: UUID
    restored_at: datetime
    backup_snapshot_id: UUID | None


class MediaRole(StrEnum):
    """Media role contract values."""

    AVATAR = "avatar"
    DOCUMENT = "document"
    OTHER = "other"


class MediaObject(BaseModel):
    """MediaObject contract schema."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    tree_id: UUID
    person_id: UUID | None
    role: MediaRole
    filename: str = Field(max_length=300)
    content_type: str
    size_bytes: int = Field(ge=0)
    created_at: datetime
    content_url: str


class MediaUploadRequest(BaseModel):
    """MediaUploadRequest contract schema."""

    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=300)
    content_type: str = Field(min_length=1, max_length=120)
    size_bytes: int = Field(ge=1)
    person_id: UUID | None = None
    role: MediaRole | None = None


class MediaUploadTicket(BaseModel):
    """MediaUploadTicket contract schema."""

    model_config = ConfigDict(extra="forbid")

    media_id: UUID
    upload_url: str
    method: Literal["PUT"] = "PUT"
    headers: dict[str, str]
    expires_at: datetime


class CompleteMediaUploadRequest(BaseModel):
    """CompleteMediaUploadRequest contract schema."""

    model_config = ConfigDict(extra="forbid")

    person_id: UUID | None = None
    role: MediaRole | None = None

    @model_validator(mode="after")
    def _reject_null_role(self) -> CompleteMediaUploadRequest:
        if "role" in self.model_fields_set and self.role is None:
            raise ValueError("role must not be null")
        return self


class MediaListResponse(BaseModel):
    """MediaListResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    media: list[MediaObject]


class SourceCitation(BaseModel):
    """SourceCitation contract schema."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    tree_id: UUID
    person_id: UUID | None
    media_object_id: UUID | None
    title: str = Field(max_length=300)
    url: str | None
    citation_text: str | None
    created_at: datetime
    updated_at: datetime


class CreateSourceCitationRequest(BaseModel):
    """CreateSourceCitationRequest contract schema."""

    model_config = ConfigDict(extra="forbid")

    person_id: UUID | None = None
    media_object_id: UUID | None = None
    title: str = Field(min_length=1, max_length=300)
    url: str | None = None
    citation_text: str | None = Field(default=None, max_length=5000)


class SourceCitationListResponse(BaseModel):
    """SourceCitationListResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    sources: list[SourceCitation]


class DeleteSourceResponse(BaseModel):
    """DeleteSourceResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    deleted_source_id: UUID


class GedcomImportMode(StrEnum):
    """GEDCOM import strategy contract values."""

    MERGE = "merge"
    REPLACE = "replace"


class GedcomVersion(StrEnum):
    """Supported GEDCOM export versions."""

    V551 = "5.5.1"
    V70 = "7.0"


class GedcomImportRequest(BaseModel):
    """GedcomImportRequest contract schema."""

    model_config = ConfigDict(extra="forbid")

    gedcom: str = Field(min_length=1)
    filename: str | None = Field(default=None, max_length=300)
    mode: GedcomImportMode = GedcomImportMode.MERGE


class GedcomImportResponse(BaseModel):
    """GedcomImportResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    tree_id: UUID
    imported_persons: int = Field(ge=0)
    imported_unions: int = Field(ge=0)
    snapshot_id: UUID
    warnings: list[str]


class GedcomExportResponse(BaseModel):
    """GedcomExportResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    filename: str
    gedcom: str
    version: GedcomVersion


class AiQueryRequest(BaseModel):
    """AiQueryRequest contract schema."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=1000)
    person_id: UUID | None = None


class AiCitation(BaseModel):
    """AiCitation contract schema."""

    model_config = ConfigDict(extra="forbid")

    person_id: UUID | None
    source_id: UUID | None
    label: str


class MergeConfidence(StrEnum):
    """Resolution confidence contract values."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class MergeCandidate(BaseModel):
    """MergeCandidate contract schema."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=200)
    score: float = Field(ge=0, le=1)
    reasons: list[str]
    confidence: MergeConfidence
    person_a: Person
    person_b: Person


class ResolutionCandidatesResponse(BaseModel):
    """ResolutionCandidatesResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    candidates: list[MergeCandidate]


class MergePersonsRequest(BaseModel):
    """MergePersonsRequest contract schema."""

    model_config = ConfigDict(extra="forbid")

    primary_person_id: UUID
    secondary_person_id: UUID
    dry_run: bool = False


class MergePersonsResponse(BaseModel):
    """MergePersonsResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    primary_person: Person
    secondary_person_id: UUID
    snapshot_id: UUID | None
    undo_token: str | None
    moved_links: int = Field(ge=0)
    dry_run: bool


class KinshipResponse(BaseModel):
    """KinshipResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    person_a_id: UUID
    person_b_id: UUID
    related: bool
    relationship: str = Field(max_length=120)
    description: str = Field(max_length=300)
    degree: int | None = Field(default=None, ge=1)
    path_person_ids: list[UUID]
    path_link_ids: list[str]


class TimelineEventType(StrEnum):
    """TimelineEvent type contract values."""

    BIRTH = "birth"
    DEATH = "death"


class TimelineEvent(BaseModel):
    """TimelineEvent contract schema."""

    model_config = ConfigDict(extra="forbid")

    id: str
    person_id: UUID | None
    person_name: str
    type: TimelineEventType
    date_raw: str
    year: int | None
    place: str | None
    label: str


class TimelineResponse(BaseModel):
    """TimelineResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    events: list[TimelineEvent]


class OriginAggregate(BaseModel):
    """OriginAggregate contract schema."""

    model_config = ConfigDict(extra="forbid")

    place: str
    count: int = Field(ge=1)
    person_ids: list[UUID]


class OriginsResponse(BaseModel):
    """OriginsResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    origins: list[OriginAggregate]
    total_persons_with_place: int = Field(ge=0)


class ExternalPersonRecord(BaseModel):
    """ExternalPersonRecord contract schema."""

    model_config = ConfigDict(extra="forbid")

    external_id: str
    provider: str
    display_name: str
    gender: Gender
    birth_date: FuzzyDate | None
    death_date: FuzzyDate | None
    birth_place: str | None
    death_place: str | None
    score: float = Field(ge=0, le=1)
    source_url: str | None


class ExternalSearchResponse(BaseModel):
    """ExternalSearchResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    query: str
    results: list[ExternalPersonRecord]
    warnings: list[str]


CreateTreeResponse.model_rebuild()
