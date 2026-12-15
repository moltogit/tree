"""Conversions between domain/application objects and HTTP schemas."""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

import orjson

from tree_app.application.dto import (
    CreateLinkResult,
    DeleteLinkResult,
    DeletePersonResult,
    ExternalPersonCandidate,
    ExternalSearchResult,
    GedcomExportResult,
    GedcomImportResult,
    LinkView,
    MediaUploadTicketResult,
    MergeCandidateResult,
    MergePersonsResult,
    QuickCreateResult,
    RestoreSnapshotResult,
    SharedTreeResult,
    SubgraphView,
    UndoResult,
    UpdatePersonResult,
)
from tree_app.domain.analytics import (
    KinshipResult,
    OriginAggregateResult,
    OriginsResult,
    TimelineEventResult,
)
from tree_app.domain.entities.person import Person as DomainPerson
from tree_app.domain.entities.tree import Tree as DomainTree
from tree_app.domain.entities.union import Union as DomainUnion
from tree_app.domain.security import ShareLink as DomainShareLink
from tree_app.domain.sources import MediaObject as DomainMediaObject
from tree_app.domain.sources import SourceCitation as DomainSourceCitation
from tree_app.domain.value_objects.fuzzy_date import FuzzyDate as DomainFuzzyDate
from tree_app.domain.value_objects.person_values import (
    Gender as DomainGender,
)
from tree_app.domain.value_objects.person_values import (
    Point as DomainPoint,
)
from tree_app.domain.versioning import Snapshot as DomainSnapshot
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http.schemas import (
    CreateLinkResponse,
    DeleteLinkResponse,
    DeletePersonResponse,
    ExternalPersonRecord,
    ExternalSearchResponse,
    FuzzyDate,
    FuzzyDatePrecision,
    FuzzyDateQualifier,
    GedcomExportResponse,
    GedcomImportResponse,
    GedcomVersion,
    Gender,
    KinshipResponse,
    Link,
    LinkKind,
    MediaObject,
    MediaRole,
    MediaUploadTicket,
    MergeCandidate,
    MergeConfidence,
    MergePersonsResponse,
    OriginAggregate,
    OriginsResponse,
    Person,
    Point,
    QuickCreatePersonResponse,
    ResolutionCandidatesResponse,
    RestoreSnapshotResponse,
    SharedPrivacyPolicy,
    SharedTreeResponse,
    ShareLink,
    ShareRole,
    Snapshot,
    SourceCitation,
    SubgraphResponse,
    TimelineEvent,
    TimelineEventType,
    TimelineResponse,
    Tree,
    UndoAction,
    UndoResponse,
    Union,
    UpdatePersonRequest,
    UpdatePersonResponse,
)


def fuzzy_date_to_schema(value: DomainFuzzyDate) -> FuzzyDate:
    """Convert a domain FuzzyDate into its contract schema."""
    return FuzzyDate(
        raw=value.raw,
        qualifier=FuzzyDateQualifier(value.qualifier.value),
        precision=FuzzyDatePrecision(value.precision.value),
        year=value.year,
        month=value.month,
        day=value.day,
        end_year=value.end_year,
        end_month=value.end_month,
        end_day=value.end_day,
    )


def fuzzy_date_from_schema(value: FuzzyDate | None) -> DomainFuzzyDate | None:
    """Build a domain FuzzyDate from its editable raw representation."""
    if value is None:
        return None
    return DomainFuzzyDate.parse(value.raw)


def point_to_schema(value: DomainPoint) -> Point:
    """Convert a domain Point into its contract schema."""
    return Point(x=value.x, y=value.y)


def point_from_schema(value: Point | None) -> DomainPoint | None:
    """Convert a contract Point into the domain value object."""
    if value is None:
        return None
    return DomainPoint(x=value.x, y=value.y)


def gender_from_schema(value: Gender) -> DomainGender:
    """Convert a contract Gender enum into the domain enum."""
    return DomainGender(value.value)


def person_to_schema(person: DomainPerson, settings: Settings) -> Person:
    """Convert a domain Person into its contract schema."""
    return Person(
        id=person.id,
        tree_id=person.tree_id,
        display_name=person.display_name,
        gender=Gender(person.gender.value),
        birth_date=(
            fuzzy_date_to_schema(person.birth_date)
            if person.birth_date is not None
            else None
        ),
        death_date=(
            fuzzy_date_to_schema(person.death_date)
            if person.death_date is not None
            else None
        ),
        birth_place=person.birth_place,
        death_place=person.death_place,
        notes=person.notes,
        position=(
            point_to_schema(person.position) if person.position is not None else None
        ),
        is_living=person.is_living(age_years=settings.living_age_years),
        created_at=person.created_at,
        updated_at=person.updated_at,
    )


def tree_to_schema(tree: DomainTree) -> Tree:
    """Convert a domain Tree into its contract schema."""
    return Tree(
        id=tree.id,
        name=tree.name,
        created_at=tree.created_at,
        updated_at=tree.updated_at,
    )


def union_to_schema(union: DomainUnion) -> Union:
    """Convert a domain Union into its contract schema."""
    return Union(
        id=union.id,
        tree_id=union.tree_id,
        partners=list(union.partners),
        children=list(union.children),
        created_at=union.created_at,
        updated_at=union.updated_at,
    )


def link_to_schema(link: LinkView) -> Link:
    """Convert an application LinkView into its contract schema."""
    return Link(
        id=link.id,
        tree_id=link.tree_id,
        kind=LinkKind(link.kind),
        source_person_id=link.source_person_id,
        target_person_id=link.target_person_id,
        union_id=link.union_id,
    )


def subgraph_to_schema(view: SubgraphView, settings: Settings) -> SubgraphResponse:
    """Convert an application SubgraphView into its contract schema."""
    return SubgraphResponse(
        tree=tree_to_schema(view.tree),
        persons=[person_to_schema(person, settings) for person in view.persons],
        unions=[union_to_schema(union) for union in view.unions],
        links=[link_to_schema(link) for link in view.links],
    )


def _iso_utc(value: Any) -> str:
    text: str = value.isoformat()
    if text.endswith("+00:00"):
        return text[:-6] + "Z"
    return text


def _fuzzy_date_payload(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    return {
        "raw": value.raw,
        "qualifier": value.qualifier.value,
        "precision": value.precision.value,
        "year": value.year,
        "month": value.month,
        "day": value.day,
        "end_year": value.end_year,
        "end_month": value.end_month,
        "end_day": value.end_day,
    }


def subgraph_to_json_bytes(view: SubgraphView, settings: Settings) -> bytes:
    """Serialize a SubgraphView directly to contract-compatible JSON bytes.

    This fast path avoids per-entity Pydantic model construction for large
    trees (5,000+ persons) while keeping the exact contract field names and
    types generated from ``SubgraphResponse`` in OpenAPI.
    """
    living_age = settings.living_age_years
    today = date.today()
    tree = view.tree
    persons_payload = [
        {
            "id": str(person.id),
            "tree_id": str(person.tree_id),
            "display_name": person.display_name,
            "gender": person.gender.value,
            "birth_date": _fuzzy_date_payload(person.birth_date),
            "death_date": _fuzzy_date_payload(person.death_date),
            "birth_place": person.birth_place,
            "death_place": person.death_place,
            "notes": person.notes,
            "position": (
                None
                if person.position is None
                else {"x": person.position.x, "y": person.position.y}
            ),
            "is_living": person.is_living(
                age_years=living_age, as_of=today
            ),
            "created_at": _iso_utc(person.created_at),
            "updated_at": _iso_utc(person.updated_at),
        }
        for person in view.persons
    ]
    unions_payload = [
        {
            "id": str(union.id),
            "tree_id": str(union.tree_id),
            "partners": [str(partner_id) for partner_id in union.partners],
            "children": [str(child_id) for child_id in union.children],
            "created_at": _iso_utc(union.created_at),
            "updated_at": _iso_utc(union.updated_at),
        }
        for union in view.unions
    ]
    links_payload = [
        {
            "id": link.id,
            "tree_id": str(link.tree_id),
            "kind": link.kind,
            "source_person_id": str(link.source_person_id),
            "target_person_id": str(link.target_person_id),
            "union_id": (
                str(link.union_id) if link.union_id is not None else None
            ),
        }
        for link in view.links
    ]
    payload: dict[str, Any] = {
        "tree": {
            "id": str(tree.id),
            "name": tree.name,
            "created_at": _iso_utc(tree.created_at),
            "updated_at": _iso_utc(tree.updated_at),
        },
        "persons": persons_payload,
        "unions": unions_payload,
        "links": links_payload,
    }
    result: bytes = orjson.dumps(payload)
    return result


def share_link_to_schema(
    share: DomainShareLink, settings: Settings
) -> ShareLink:
    """Convert a domain ShareLink into its contract schema with public URL."""
    base_url = settings.public_base_url.rstrip("/")
    return ShareLink(
        id=share.id,
        tree_id=share.tree_id,
        role=ShareRole(share.role.value),
        redact_living=share.redact_living,
        token=share.token,
        url=f"{base_url}/share/{share.token}",
        created_at=share.created_at,
        expires_at=share.expires_at,
        revoked_at=share.revoked_at,
    )


def shared_tree_to_schema(
    result: SharedTreeResult, settings: Settings
) -> SharedTreeResponse:
    """Convert a SharedTreeResult into its contract schema."""
    view = result.subgraph
    return SharedTreeResponse(
        tree=tree_to_schema(view.tree),
        persons=[person_to_schema(person, settings) for person in view.persons],
        unions=[union_to_schema(union) for union in view.unions],
        links=[link_to_schema(link) for link in view.links],
        role=ShareRole(result.role),
        redacted_person_ids=list(result.redacted_person_ids),
        policy=SharedPrivacyPolicy(redact_living=result.redact_living),
    )


def quick_create_response(
    result: QuickCreateResult, settings: Settings
) -> QuickCreatePersonResponse:
    """Build a quick-create HTTP response from its use-case result."""
    return QuickCreatePersonResponse(
        person=person_to_schema(result.person, settings),
        links=[link_to_schema(link) for link in result.links],
        union=(union_to_schema(result.union) if result.union is not None else None),
        undo_token=result.undo_token,
    )


def update_person_response(
    result: UpdatePersonResult, settings: Settings
) -> UpdatePersonResponse:
    """Build an update-person HTTP response from its use-case result."""
    return UpdatePersonResponse(
        person=person_to_schema(result.person, settings),
        undo_token=result.undo_token,
    )


def update_person_changes_from_schema(
    payload: UpdatePersonRequest,
) -> dict[str, object]:
    """Translate a PATCH payload into the domain change mapping."""
    changes: dict[str, object] = {}
    fields_set = payload.model_fields_set
    if "display_name" in fields_set:
        assert payload.display_name is not None
        changes["display_name"] = payload.display_name
    if "gender" in fields_set:
        assert payload.gender is not None
        changes["gender"] = gender_from_schema(payload.gender)
    if "birth_date" in fields_set:
        changes["birth_date"] = fuzzy_date_from_schema(payload.birth_date)
    if "death_date" in fields_set:
        changes["death_date"] = fuzzy_date_from_schema(payload.death_date)
    if "birth_place" in fields_set:
        changes["birth_place"] = payload.birth_place
    if "death_place" in fields_set:
        changes["death_place"] = payload.death_place
    if "notes" in fields_set:
        changes["notes"] = payload.notes
    if "position" in fields_set:
        changes["position"] = point_from_schema(payload.position)
    return changes


def delete_person_response(result: DeletePersonResult) -> DeletePersonResponse:
    """Build a delete-person HTTP response."""
    return DeletePersonResponse(
        deleted_person_id=result.deleted_person_id,
        undo_token=result.undo_token,
    )


def create_link_response(result: CreateLinkResult) -> CreateLinkResponse:
    """Build a create-link HTTP response."""
    return CreateLinkResponse(
        link=link_to_schema(result.link),
        union=(union_to_schema(result.union) if result.union is not None else None),
        undo_token=result.undo_token,
    )


def delete_link_response(result: DeleteLinkResult) -> DeleteLinkResponse:
    """Build a delete-link HTTP response."""
    return DeleteLinkResponse(
        deleted_link_id=result.deleted_link_id,
        undo_token=result.undo_token,
    )


def undo_response(result: UndoResult) -> UndoResponse:
    """Build an undo HTTP response."""
    return UndoResponse(
        undone=result.undone,
        action=UndoAction(result.action),
        tree_id=result.tree_id,
    )


def snapshot_to_schema(snapshot: DomainSnapshot) -> Snapshot:
    """Convert a domain Snapshot into its contract schema."""
    return Snapshot(
        id=snapshot.id,
        tree_id=snapshot.tree_id,
        label=snapshot.label,
        reason=snapshot.reason,
        created_at=snapshot.created_at,
        person_count=snapshot.person_count,
        union_count=snapshot.union_count,
    )


def restore_snapshot_response(
    result: RestoreSnapshotResult,
) -> RestoreSnapshotResponse:
    """Build a restore-snapshot HTTP response."""
    return RestoreSnapshotResponse(
        snapshot_id=result.snapshot_id,
        restored_at=result.restored_at,
        backup_snapshot_id=result.backup_snapshot_id,
    )


def media_object_to_schema(
    media: DomainMediaObject, settings: Settings
) -> MediaObject:
    """Convert a domain MediaObject into its contract schema."""
    return MediaObject(
        id=media.id,
        tree_id=media.tree_id,
        person_id=media.person_id,
        role=MediaRole(media.role.value),
        filename=media.filename,
        content_type=media.content_type,
        size_bytes=media.size_bytes,
        created_at=media.created_at,
        content_url=media.content_url(settings.api_prefix),
    )


def media_upload_ticket_to_schema(
    result: MediaUploadTicketResult,
) -> MediaUploadTicket:
    """Convert a presigned upload ticket DTO into its contract schema."""
    return MediaUploadTicket(
        media_id=result.media_id,
        upload_url=result.upload_url,
        method=result.method,
        headers=result.headers,
        expires_at=result.expires_at,
    )


def source_citation_to_schema(
    source: DomainSourceCitation,
) -> SourceCitation:
    """Convert a domain SourceCitation into its contract schema."""
    return SourceCitation(
        id=source.id,
        tree_id=source.tree_id,
        person_id=source.person_id,
        media_object_id=source.media_object_id,
        title=source.title,
        url=source.url,
        citation_text=source.citation_text,
        created_at=source.created_at,
        updated_at=source.updated_at,
    )

def gedcom_import_result_to_schema(
    result: GedcomImportResult,
) -> GedcomImportResponse:
    """Build an import-GEDCOM HTTP response from its use-case result."""
    return GedcomImportResponse(
        tree_id=result.tree_id,
        imported_persons=result.imported_persons,
        imported_unions=result.imported_unions,
        snapshot_id=result.snapshot_id,
        warnings=list(result.warnings),
    )


def gedcom_export_result_to_schema(
    result: GedcomExportResult,
) -> GedcomExportResponse:
    """Build an export-GEDCOM HTTP response from its use-case result."""
    return GedcomExportResponse(
        filename=result.filename,
        gedcom=result.gedcom,
        version=GedcomVersion(result.version),
    )


def merge_candidate_to_schema(
    candidate: MergeCandidateResult, settings: Settings
) -> MergeCandidate:
    """Convert an application merge candidate into its contract schema."""
    return MergeCandidate(
        id=candidate.candidate_id,
        score=candidate.score,
        reasons=list(candidate.reasons),
        confidence=MergeConfidence(candidate.confidence),
        person_a=person_to_schema(candidate.person_a, settings),
        person_b=person_to_schema(candidate.person_b, settings),
    )


def resolution_candidates_response(
    candidates: list[MergeCandidateResult], settings: Settings
) -> ResolutionCandidatesResponse:
    """Build the list-candidates HTTP response."""
    return ResolutionCandidatesResponse(
        candidates=[
            merge_candidate_to_schema(candidate, settings) for candidate in candidates
        ]
    )


def merge_persons_response(
    result: MergePersonsResult, settings: Settings
) -> MergePersonsResponse:
    """Build the merge-persons HTTP response."""
    return MergePersonsResponse(
        primary_person=person_to_schema(result.primary_person, settings),
        secondary_person_id=result.secondary_person_id,
        snapshot_id=result.snapshot_id,
        undo_token=result.undo_token,
        moved_links=result.moved_links,
        dry_run=result.dry_run,
    )


def kinship_response(
    person_a_id: UUID, person_b_id: UUID, result: KinshipResult
) -> KinshipResponse:
    """Build the kinship HTTP response echoing the queried person ids."""
    return KinshipResponse(
        person_a_id=person_a_id,
        person_b_id=person_b_id,
        related=result.related,
        relationship=result.relationship,
        description=result.description,
        degree=result.degree,
        path_person_ids=list(result.path_person_ids),
        path_link_ids=list(result.path_link_ids),
    )


def timeline_event_to_schema(event: TimelineEventResult) -> TimelineEvent:
    """Convert a domain timeline event into its contract schema."""
    return TimelineEvent(
        id=event.id,
        person_id=event.person_id,
        person_name=event.person_name,
        type=TimelineEventType(event.type),
        date_raw=event.date_raw,
        year=event.year,
        place=event.place,
        label=event.label,
    )


def timeline_response(events: list[TimelineEventResult]) -> TimelineResponse:
    """Build the timeline HTTP response."""
    return TimelineResponse(
        events=[timeline_event_to_schema(event) for event in events]
    )


def origin_aggregate_to_schema(origin: OriginAggregateResult) -> OriginAggregate:
    """Convert a domain origins aggregate into its contract schema."""
    return OriginAggregate(
        place=origin.place,
        count=origin.count,
        person_ids=list(origin.person_ids),
    )


def origins_response(result: OriginsResult) -> OriginsResponse:
    """Build the origins HTTP response."""
    return OriginsResponse(
        origins=[origin_aggregate_to_schema(origin) for origin in result.origins],
        total_persons_with_place=result.total_persons_with_place,
    )


def external_person_candidate_to_schema(
    candidate: ExternalPersonCandidate,
) -> ExternalPersonRecord:
    """Convert an external candidate DTO into its contract schema."""
    return ExternalPersonRecord(
        external_id=candidate.external_id,
        provider=candidate.provider,
        display_name=candidate.display_name,
        gender=Gender(candidate.gender.value),
        birth_date=(
            fuzzy_date_to_schema(candidate.birth_date)
            if candidate.birth_date is not None
            else None
        ),
        death_date=(
            fuzzy_date_to_schema(candidate.death_date)
            if candidate.death_date is not None
            else None
        ),
        birth_place=candidate.birth_place,
        death_place=candidate.death_place,
        score=candidate.score,
        source_url=candidate.source_url,
    )


def external_search_result_to_schema(
    result: ExternalSearchResult,
) -> ExternalSearchResponse:
    """Convert an external search DTO into its contract schema."""
    return ExternalSearchResponse(
        provider=result.provider,
        query=result.query,
        results=[
            external_person_candidate_to_schema(candidate)
            for candidate in result.results
        ],
        warnings=list(result.warnings),
    )
