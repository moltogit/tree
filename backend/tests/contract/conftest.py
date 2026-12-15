"""Contract test fixtures: frozen OpenAPI document and an in-memory TreeService fake."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import UUID, uuid4

import pytest
import yaml
from fastapi import FastAPI

from tree_app.application.dto import (
    CreateLinkResult,
    CreateTreeResult,
    DeleteLinkResult,
    DeletePersonResult,
    ExternalPersonCandidate,
    ExternalSearchResult,
    GedcomExportResult,
    GedcomImportResult,
    LinkView,
    MediaContentResult,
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
from tree_app.application.link_ids import (
    make_parent_child_link_id,
    make_partner_link_id,
)
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain import (
    ConflictError,
    ForbiddenError,
    FuzzyDate,
    Gender,
    MediaObject,
    MediaRole,
    MediaStatus,
    NotFoundError,
    Person,
    Point,
    SelfRelationshipError,
    ShareExpiredError,
    ShareLink,
    ShareRevokedError,
    ShareRole,
    Snapshot,
    SourceCitation,
    Tree,
    Union,
    ValidationError,
    sanitize_filename,
)
from tree_app.domain.analytics import (
    KinshipResult,
    OriginAggregateResult,
    OriginsResult,
    TimelineEventResult,
)
from tree_app.domain.security import LivingPersonRedactionPolicy
from tree_app.domain.sources import (
    default_role_for_content_type,
    validate_media_content_type,
    validate_media_size,
)
from tree_app.domain.value_objects.readiness import CheckState
from tree_app.infrastructure.auth.tokens import generate_share_token
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http import create_app

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
PATCH_FIELDS = frozenset(
    {
        "display_name",
        "gender",
        "birth_date",
        "death_date",
        "birth_place",
        "death_place",
        "notes",
        "position",
    }
)


class StaticChecker:
    """Minimal readiness checker with a fixed state."""

    def __init__(self, name: str, state: CheckState = CheckState.OK) -> None:
        self.name = name
        self.state = state

    async def check(self) -> CheckState:
        return self.state


def _union_links(union: Union) -> list[LinkView]:
    links: list[LinkView] = []
    if len(union.partners) == 2:
        first, second = sorted(union.partners, key=str)
        links.append(
            LinkView(
                id=make_partner_link_id(union.id, first, second),
                tree_id=union.tree_id,
                kind="partner",
                source_person_id=first,
                target_person_id=second,
                union_id=union.id,
            )
        )
    for parent_id in union.partners:
        for child_id in union.children:
            links.append(
                LinkView(
                    id=make_parent_child_link_id(union.id, parent_id, child_id),
                    tree_id=union.tree_id,
                    kind="parent_child",
                    source_person_id=parent_id,
                    target_person_id=child_id,
                    union_id=union.id,
                )
            )
    return links


class FakeTreeService:
    """In-memory implementation of the W1-M2 TreeService interface."""

    def __init__(self) -> None:
        self.trees: dict[UUID, Tree] = {}
        self.persons: dict[UUID, Person] = {}
        self.unions: dict[UUID, Union] = {}
        self.undo_actions: dict[str, str] = {}
        self.errors: dict[str, Exception] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.default_undo_action = "quick_create"

    def _record(self, method: str, **kwargs: Any) -> None:
        self.calls.append((method, kwargs))
        error = self.errors.get(method)
        if error is not None:
            raise error

    def _tree_for(self, tree_id: UUID) -> Tree:
        existing = self.trees.get(tree_id)
        if existing is not None:
            return existing
        tree = Tree(id=tree_id, name="Mi árbol", created_at=NOW, updated_at=NOW)
        self.trees[tree_id] = tree
        return tree

    def _person_for(self, person_id: UUID) -> Person:
        existing = self.persons.get(person_id)
        if existing is not None:
            return existing
        person = Person.create(uuid4(), now=NOW, person_id=person_id)
        self.persons[person_id] = person
        return person

    async def list_trees(self) -> list[Tree]:
        self._record("list_trees")
        return list(self.trees.values())

    async def create_tree(
        self, name: str = "Mi árbol", create_root_person: bool = True
    ) -> CreateTreeResult:
        self._record("create_tree", name=name, create_root_person=create_root_person)
        tree = Tree.create(name, now=NOW)
        self.trees[tree.id] = tree
        root_person: Person | None = None
        if create_root_person:
            root_person = Person.create(tree.id, now=NOW)
            self.persons[root_person.id] = root_person
        return CreateTreeResult(tree=tree, root_person=root_person)

    async def get_tree(self, tree_id: UUID) -> Tree:
        self._record("get_tree", tree_id=tree_id)
        return self._tree_for(tree_id)

    async def update_tree(self, tree_id: UUID, name: str) -> Tree:
        self._record("update_tree", tree_id=tree_id, name=name)
        tree = self._tree_for(tree_id)
        tree.rename(name, now=NOW)
        return tree

    async def get_subgraph(
        self,
        tree_id: UUID,
        root_person_id: UUID | None = None,
        depth: int = 12,
    ) -> SubgraphView:
        self._record(
            "get_subgraph",
            tree_id=tree_id,
            root_person_id=root_person_id,
            depth=depth,
        )
        tree = self._tree_for(tree_id)
        persons = [p for p in self.persons.values() if p.tree_id == tree_id]
        unions = [u for u in self.unions.values() if u.tree_id == tree_id]
        links = sorted(
            (link for union in unions for link in _union_links(union)),
            key=lambda link: link.id,
        )
        return SubgraphView(tree=tree, persons=persons, unions=unions, links=links)

    async def quick_create_person(
        self,
        tree_id: UUID,
        *,
        display_name: str | None = None,
        position: Point | None = None,
        relative_to_person_id: UUID | None = None,
        relation_kind: str | None = None,
    ) -> QuickCreateResult:
        self._record(
            "quick_create_person",
            tree_id=tree_id,
            display_name=display_name,
            position=position,
            relative_to_person_id=relative_to_person_id,
            relation_kind=relation_kind,
        )
        self._tree_for(tree_id)
        person = Person.create(tree_id, display_name, position=position, now=NOW)
        self.persons[person.id] = person
        result_union: Union | None = None
        links: list[LinkView] = []
        if relative_to_person_id is not None:
            if relation_kind is None:
                raise ValidationError(
                    "relation_kind is required when relative_to_person_id is set"
                )
            relative = self._person_for(relative_to_person_id)
            if relation_kind == "parent":
                result_union = Union.create(
                    tree_id, partners=[person.id], children=[relative.id], now=NOW
                )
            elif relation_kind == "partner":
                result_union = Union.create(
                    tree_id, partners=[relative.id, person.id], now=NOW
                )
            elif relation_kind == "child":
                result_union = Union.create(
                    tree_id, partners=[relative.id], children=[person.id], now=NOW
                )
            else:
                raise ValidationError(
                    "relation_kind must be one of parent, partner, child"
                )
            self.unions[result_union.id] = result_union
            links = sorted(
                (
                    link
                    for link in _union_links(result_union)
                    if person.id in (link.source_person_id, link.target_person_id)
                ),
                key=lambda link: link.id,
            )
        token = str(uuid4())
        self.undo_actions[token] = "quick_create"
        return QuickCreateResult(
            person=person,
            links=links,
            union=result_union,
            undo_token=token,
        )

    async def get_person(self, person_id: UUID) -> Person:
        self._record("get_person", person_id=person_id)
        return self._person_for(person_id)

    async def update_person(
        self, person_id: UUID, changes: Mapping[str, object]
    ) -> UpdatePersonResult:
        recorded = dict(changes)
        self._record("update_person", person_id=person_id, changes=recorded)
        current = self._person_for(person_id)
        unknown = set(changes) - PATCH_FIELDS
        if unknown:
            raise ValidationError(
                "Unknown person fields: " + ", ".join(sorted(unknown))
            )
        data: dict[str, Any] = {
            "display_name": current.display_name,
            "gender": current.gender,
            "birth_date": current.birth_date,
            "death_date": current.death_date,
            "birth_place": current.birth_place,
            "death_place": current.death_place,
            "notes": current.notes,
            "position": current.position,
        }
        for key, value in changes.items():
            data[key] = value
        updated = Person(
            id=current.id,
            tree_id=current.tree_id,
            created_at=current.created_at,
            updated_at=NOW,
            **data,
        )
        self.persons[person_id] = updated
        token = str(uuid4())
        self.undo_actions[token] = "update_person"
        return UpdatePersonResult(person=updated, undo_token=token)

    async def delete_person(self, person_id: UUID) -> DeletePersonResult:
        self._record("delete_person", person_id=person_id)
        person = self.persons.pop(person_id, None)
        if person is not None:
            for union in list(self.unions.values()):
                if person_id in union.partners:
                    union.remove_partner(person_id, now=NOW)
                if person_id in union.children:
                    union.remove_child(person_id, now=NOW)
        token = str(uuid4())
        self.undo_actions[token] = "delete_person"
        return DeletePersonResult(deleted_person_id=person_id, undo_token=token)

    async def create_link(
        self,
        tree_id: UUID,
        *,
        kind: str,
        person_id: UUID,
        other_person_id: UUID,
    ) -> CreateLinkResult:
        self._record(
            "create_link",
            tree_id=tree_id,
            kind=kind,
            person_id=person_id,
            other_person_id=other_person_id,
        )
        self._tree_for(tree_id)
        if person_id == other_person_id:
            raise SelfRelationshipError("A person cannot be linked to themself")
        if kind == "partner":
            union = Union.create(
                tree_id, partners=[person_id, other_person_id], now=NOW
            )
            first, second = sorted((person_id, other_person_id), key=str)
            link = LinkView(
                id=make_partner_link_id(union.id, first, second),
                tree_id=tree_id,
                kind="partner",
                source_person_id=first,
                target_person_id=second,
                union_id=union.id,
            )
        elif kind == "parent_child":
            union = Union.create(
                tree_id, partners=[person_id], children=[other_person_id], now=NOW
            )
            link = LinkView(
                id=make_parent_child_link_id(union.id, person_id, other_person_id),
                tree_id=tree_id,
                kind="parent_child",
                source_person_id=person_id,
                target_person_id=other_person_id,
                union_id=union.id,
            )
        else:
            raise ValidationError("kind must be partner or parent_child")
        self.unions[union.id] = union
        token = str(uuid4())
        self.undo_actions[token] = "create_link"
        return CreateLinkResult(link=link, union=union, undo_token=token)

    async def delete_link(self, tree_id: UUID, link_id: str) -> DeleteLinkResult:
        self._record("delete_link", tree_id=tree_id, link_id=link_id)
        token = str(uuid4())
        self.undo_actions[token] = "delete_link"
        return DeleteLinkResult(deleted_link_id=link_id, undo_token=token)

    async def undo(self, tree_id: UUID, undo_token: str) -> UndoResult:
        self._record("undo", tree_id=tree_id, undo_token=undo_token)
        action = self.undo_actions.pop(undo_token, self.default_undo_action)
        return UndoResult(undone=True, action=action, tree_id=tree_id)


class FakeShareService:
    """In-memory ShareService fake for HTTP contract and Schemathesis tests."""

    def __init__(self, tree_service: FakeTreeService) -> None:
        self.tree_service = tree_service
        self.shares_by_id: dict[UUID, ShareLink] = {}
        self.shares_by_token: dict[str, ShareLink] = {}
        self.errors: dict[str, Exception] = {}
        self.token_errors: dict[str, Exception] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def _record(self, method: str, **kwargs: Any) -> None:
        self.calls.append((method, kwargs))
        error = self.errors.get(method)
        if error is not None:
            raise error

    @staticmethod
    def _redaction_policy() -> LivingPersonRedactionPolicy:
        return LivingPersonRedactionPolicy(age_years=100)

    def seed_share(
        self,
        tree_id: UUID,
        *,
        token: str | None = None,
        role: ShareRole = ShareRole.EDITOR,
        redact_living: bool = True,
        expires_at: datetime | None = None,
        revoked_at: datetime | None = None,
    ) -> ShareLink:
        share = ShareLink(
            id=uuid4(),
            tree_id=tree_id,
            token=token if token is not None else generate_share_token(),
            role=role,
            redact_living=redact_living,
            created_at=NOW,
            expires_at=expires_at,
            revoked_at=revoked_at,
        )
        self.shares_by_id[share.id] = share
        self.shares_by_token[share.token] = share
        return share

    def _store(self, share: ShareLink) -> ShareLink:
        self.shares_by_id[share.id] = share
        self.shares_by_token[share.token] = share
        return share

    def _resolve(self, token: str, *, require_editor: bool = False) -> ShareLink:
        if token in self.token_errors:
            raise self.token_errors[token]
        if not token or not token.strip() or len(token) > 128:
            raise NotFoundError("Share link not found", code="share_not_found")
        share = self.shares_by_token.get(token)
        if share is None:
            # Schemathesis generates arbitrary tokens; keep them valid and active
            # so every implemented sharing operation can be exercised.
            tree_id = next(iter(self.tree_service.trees), uuid4())
            try:
                share = self.seed_share(
                    tree_id, token=token, role=ShareRole.EDITOR
                )
            except ValidationError as exc:
                raise NotFoundError(
                    "Share link not found", code="share_not_found"
                ) from exc
        if share.revoked_at is not None:
            raise ShareRevokedError(
                "Share link has been revoked", code="share_revoked"
            )
        if share.expires_at is not None and share.expires_at <= datetime.now(UTC):
            raise ShareExpiredError("Share link has expired", code="share_expired")
        if require_editor and share.role is not ShareRole.EDITOR:
            raise ForbiddenError("Editor role required", code="forbidden")
        return share

    def _redact(self, person: Person, share: ShareLink) -> Person:
        if not share.redact_living:
            return person
        redacted, _ = self._redaction_policy().redact_person(person)
        return redacted

    async def create_share(
        self,
        tree_id: UUID,
        *,
        role: str = "viewer",
        redact_living: bool = True,
        expires_in_days: int | None = None,
    ) -> ShareLink:
        self._record(
            "create_share",
            tree_id=tree_id,
            role=role,
            redact_living=redact_living,
            expires_in_days=expires_in_days,
        )
        try:
            parsed_role = ShareRole(role)
        except ValueError as exc:
            raise ValidationError("role must be viewer or editor") from exc
        if expires_in_days is not None and not 1 <= expires_in_days <= 3650:
            raise ValidationError("expires_in_days must be between 1 and 3650")
        await self.tree_service.get_tree(tree_id)
        now = datetime.now(UTC)
        expires_at = (
            now + timedelta(days=expires_in_days)
            if expires_in_days is not None
            else None
        )
        share = ShareLink(
            id=uuid4(),
            tree_id=tree_id,
            token=generate_share_token(),
            role=parsed_role,
            redact_living=redact_living,
            created_at=now,
            expires_at=expires_at,
        )
        return self._store(share)

    async def list_shares(self, tree_id: UUID) -> list[ShareLink]:
        self._record("list_shares", tree_id=tree_id)
        shares = [
            share for share in self.shares_by_id.values() if share.tree_id == tree_id
        ]
        return sorted(shares, key=lambda item: (item.created_at, str(item.id)), reverse=True)

    async def revoke_share(self, tree_id: UUID, share_id: UUID) -> ShareLink:
        self._record("revoke_share", tree_id=tree_id, share_id=share_id)
        share = self.shares_by_id.get(share_id)
        if share is None or share.tree_id != tree_id:
            raise NotFoundError("Share link not found", code="share_not_found")
        if share.revoked_at is not None:
            return share
        revoked = replace(share, revoked_at=datetime.now(UTC))
        return self._store(revoked)

    async def resolve_active_share(
        self, token: str, *, require_editor: bool = False
    ) -> ShareLink:
        self._record(
            "resolve_active_share", token=token, require_editor=require_editor
        )
        return self._resolve(token, require_editor=require_editor)

    async def get_shared_tree(self, token: str) -> SharedTreeResult:
        self._record("get_shared_tree", token=token)
        share = self._resolve(token)
        subgraph = await self.tree_service.get_subgraph(share.tree_id)
        redacted_ids: list[UUID] = []
        if share.redact_living:
            persons, redacted_ids = self._redaction_policy().redact_persons(
                subgraph.persons
            )
            subgraph = SubgraphView(
                tree=subgraph.tree,
                persons=persons,
                unions=subgraph.unions,
                links=subgraph.links,
            )
        return SharedTreeResult(
            share=share,
            subgraph=subgraph,
            redacted_person_ids=redacted_ids,
            role=share.role.value,
            redact_living=share.redact_living,
        )

    async def quick_create_shared_person(
        self,
        token: str,
        *,
        display_name: str | None = None,
        position: Point | None = None,
        relative_to_person_id: UUID | None = None,
        relation_kind: str | None = None,
    ) -> QuickCreateResult:
        self._record(
            "quick_create_shared_person",
            token=token,
            display_name=display_name,
            position=position,
            relative_to_person_id=relative_to_person_id,
            relation_kind=relation_kind,
        )
        share = self._resolve(token, require_editor=True)
        result = await self.tree_service.quick_create_person(
            share.tree_id,
            display_name=display_name,
            position=position,
            relative_to_person_id=relative_to_person_id,
            relation_kind=relation_kind,
        )
        return QuickCreateResult(
            person=self._redact(result.person, share),
            links=result.links,
            union=result.union,
            undo_token=result.undo_token,
        )

    async def update_shared_person(
        self, token: str, person_id: UUID, changes: Mapping[str, object]
    ) -> UpdatePersonResult:
        self._record(
            "update_shared_person",
            token=token,
            person_id=person_id,
            changes=dict(changes),
        )
        share = self._resolve(token, require_editor=True)
        result = await self.tree_service.update_person(person_id, changes)
        return UpdatePersonResult(
            person=self._redact(result.person, share),
            undo_token=result.undo_token,
        )

    async def delete_shared_person(
        self, token: str, person_id: UUID
    ) -> DeletePersonResult:
        self._record("delete_shared_person", token=token, person_id=person_id)
        self._resolve(token, require_editor=True)
        return await self.tree_service.delete_person(person_id)

    async def create_shared_link(
        self,
        token: str,
        *,
        kind: str,
        person_id: UUID,
        other_person_id: UUID,
    ) -> CreateLinkResult:
        self._record(
            "create_shared_link",
            token=token,
            kind=kind,
            person_id=person_id,
            other_person_id=other_person_id,
        )
        share = self._resolve(token, require_editor=True)
        return await self.tree_service.create_link(
            share.tree_id,
            kind=kind,
            person_id=person_id,
            other_person_id=other_person_id,
        )

    async def delete_shared_link(self, token: str, link_id: str) -> DeleteLinkResult:
        self._record("delete_shared_link", token=token, link_id=link_id)
        share = self._resolve(token, require_editor=True)
        return await self.tree_service.delete_link(share.tree_id, link_id)

    async def undo_shared_operation(
        self, token: str, undo_token: str
    ) -> UndoResult:
        self._record(
            "undo_shared_operation", token=token, undo_token=undo_token
        )
        share = self._resolve(token, require_editor=True)
        return await self.tree_service.undo(share.tree_id, undo_token)


class FakeSnapshotService:
    """In-memory SnapshotService fake for HTTP contract and Schemathesis tests."""

    def __init__(self, tree_service: FakeTreeService) -> None:
        self.tree_service = tree_service
        self.snapshots: dict[UUID, Snapshot] = {}
        self.errors: dict[str, Exception] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def _record(self, method: str, **kwargs: Any) -> None:
        self.calls.append((method, kwargs))
        error = self.errors.get(method)
        if error is not None:
            raise error

    def seed_snapshot(
        self,
        tree_id: UUID,
        *,
        snapshot_id: UUID | None = None,
        label: str | None = None,
        reason: str | None = None,
        person_count: int = 0,
        union_count: int = 0,
        created_at: datetime | None = None,
    ) -> Snapshot:
        snapshot = Snapshot.create(
            tree_id,
            snapshot_id=snapshot_id,
            label=label,
            reason=reason,
            person_count=person_count,
            union_count=union_count,
            now=created_at if created_at is not None else NOW,
        )
        self.snapshots[snapshot.id] = snapshot
        return snapshot

    async def create_snapshot(
        self,
        tree_id: UUID,
        *,
        label: str | None = None,
        reason: str | None = None,
    ) -> Snapshot:
        self._record(
            "create_snapshot", tree_id=tree_id, label=label, reason=reason
        )
        await self.tree_service.get_tree(tree_id)
        person_count = sum(
            1
            for person in self.tree_service.persons.values()
            if person.tree_id == tree_id
        )
        union_count = sum(
            1
            for union in self.tree_service.unions.values()
            if union.tree_id == tree_id
        )
        return self.seed_snapshot(
            tree_id,
            label=label,
            reason=reason,
            person_count=person_count,
            union_count=union_count,
            created_at=datetime.now(UTC),
        )

    async def list_snapshots(self, tree_id: UUID) -> list[Snapshot]:
        self._record("list_snapshots", tree_id=tree_id)
        await self.tree_service.get_tree(tree_id)
        snapshots = [
            snapshot
            for snapshot in self.snapshots.values()
            if snapshot.tree_id == tree_id
        ]
        return sorted(
            snapshots,
            key=lambda item: (item.created_at, str(item.id)),
            reverse=True,
        )

    async def restore_snapshot(
        self, tree_id: UUID, snapshot_id: UUID
    ) -> RestoreSnapshotResult:
        self._record(
            "restore_snapshot", tree_id=tree_id, snapshot_id=snapshot_id
        )
        await self.tree_service.get_tree(tree_id)
        snapshot = self.snapshots.get(snapshot_id)
        if snapshot is None or snapshot.tree_id != tree_id:
            self.seed_snapshot(tree_id, snapshot_id=snapshot_id)
        now = datetime.now(UTC)
        backup = self.seed_snapshot(
            tree_id,
            label="Antes de restaurar",
            reason="pre_restore",
            created_at=now,
        )
        return RestoreSnapshotResult(
            snapshot_id=snapshot_id,
            restored_at=now,
            backup_snapshot_id=backup.id,
        )


class FakeMediaService:
    """In-memory MediaService fake for HTTP contract and Schemathesis tests."""

    def __init__(
        self, tree_service: FakeTreeService, *, strict: bool = False
    ) -> None:
        self.tree_service = tree_service
        self.strict = strict
        self.media_by_id: dict[UUID, MediaObject] = {}
        self.objects: dict[str, bytes] = {}
        self.allowed_types = [
            "image/jpeg",
            "image/png",
            "image/webp",
            "image/gif",
            "application/pdf",
        ]
        self.max_bytes = 26214400
        self.errors: dict[str, Exception] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def _record(self, method: str, **kwargs: Any) -> None:
        self.calls.append((method, kwargs))
        error = self.errors.get(method)
        if error is not None:
            raise error

    def seed_media(
        self,
        tree_id: UUID,
        *,
        media_id: UUID | None = None,
        person_id: UUID | None = None,
        role: MediaRole = MediaRole.AVATAR,
        filename: str = "foto.png",
        content_type: str = "image/png",
        size_bytes: int = 4,
        status: MediaStatus = MediaStatus.READY,
        content: bytes = b"data",
        created_at: datetime = NOW,
    ) -> MediaObject:
        identifier = media_id or uuid4()
        media = MediaObject(
            id=identifier,
            tree_id=tree_id,
            person_id=person_id,
            role=role,
            filename=filename,
            content_type=content_type,
            size_bytes=size_bytes,
            storage_key=f"trees/{tree_id}/media/{identifier}/{filename}",
            status=status,
            created_at=created_at,
            uploaded_at=created_at if status is MediaStatus.READY else None,
        )
        self.media_by_id[identifier] = media
        if status is MediaStatus.READY:
            self.objects[media.storage_key] = content
        return media

    def put_object(self, media_id: UUID, content: bytes = b"data") -> None:
        media = self.media_by_id[media_id]
        self.objects[media.storage_key] = content

    async def create_upload_ticket(
        self,
        tree_id: UUID,
        *,
        filename: str,
        content_type: str,
        size_bytes: int,
        person_id: UUID | None = None,
        role: MediaRole | str | None = None,
    ) -> MediaUploadTicketResult:
        self._record(
            "create_upload_ticket",
            tree_id=tree_id,
            filename=filename,
            content_type=content_type,
            size_bytes=size_bytes,
            person_id=person_id,
            role=role,
        )
        await self.tree_service.get_tree(tree_id)
        if self.strict:
            safe_name = sanitize_filename(filename)
            normalized_type = validate_media_content_type(
                content_type, allowed_types=self.allowed_types
            )
            validated_size = validate_media_size(
                size_bytes, max_bytes=self.max_bytes
            )
        else:
            try:
                safe_name = sanitize_filename(filename)
            except ValidationError:
                safe_name = "archivo"
            safe_name = safe_name[:300]
            normalized_type = (
                content_type.strip().lower()[:120] or "application/octet-stream"
            )
            validated_size = max(size_bytes, 0)
        resolved_role = (
            default_role_for_content_type(normalized_type)
            if role is None
            else MediaRole(role)
        )
        media = self.seed_media(
            tree_id,
            person_id=person_id,
            role=resolved_role,
            filename=safe_name,
            content_type=normalized_type,
            size_bytes=validated_size,
            status=MediaStatus.PENDING,
            created_at=datetime.now(UTC),
        )
        expires_at = datetime.now(UTC) + timedelta(seconds=900)
        return MediaUploadTicketResult(
            media_id=media.id,
            upload_url=(
                f"http://localhost:9000/tree-media/{quote(media.storage_key, safe='/')}"
                "?X-Amz-Expires=900&X-Amz-Signature=fake"
            ),
            method="PUT",
            headers={"Content-Type": normalized_type},
            expires_at=expires_at,
        )

    async def complete_upload(
        self,
        tree_id: UUID,
        media_id: UUID,
        *,
        person_id: Any = None,
        role: Any = None,
    ) -> MediaObject:
        self._record(
            "complete_upload",
            tree_id=tree_id,
            media_id=media_id,
            person_id=person_id,
            role=role,
        )
        await self.tree_service.get_tree(tree_id)
        media = self.media_by_id.get(media_id)
        if media is None or media.tree_id != tree_id:
            raise NotFoundError("Media not found", code="media_not_found")
        if (
            media.status is not MediaStatus.READY
            and media.storage_key not in self.objects
        ):
            raise ConflictError(
                "Media object has not been uploaded",
                code="media_not_uploaded",
            )
        target_person = media.person_id if person_id is None else person_id
        target_role = media.role if role is None else MediaRole(role)
        updated = MediaObject(
            id=media.id,
            tree_id=media.tree_id,
            person_id=target_person,
            role=target_role,
            filename=media.filename,
            content_type=media.content_type,
            size_bytes=media.size_bytes,
            storage_key=media.storage_key,
            status=MediaStatus.READY,
            created_at=media.created_at,
            uploaded_at=media.uploaded_at or datetime.now(UTC),
        )
        self.media_by_id[media_id] = updated
        return updated

    async def list_media(
        self, tree_id: UUID, person_id: UUID | None = None
    ) -> list[MediaObject]:
        self._record("list_media", tree_id=tree_id, person_id=person_id)
        await self.tree_service.get_tree(tree_id)
        items = [
            media
            for media in self.media_by_id.values()
            if media.tree_id == tree_id
            and media.status is MediaStatus.READY
            and (person_id is None or media.person_id == person_id)
        ]
        return sorted(
            items,
            key=lambda item: (item.created_at, str(item.id)),
            reverse=True,
        )

    async def get_media_content(self, media_id: UUID) -> MediaContentResult:
        self._record("get_media_content", media_id=media_id)
        media = self.media_by_id.get(media_id)
        if media is None:
            media = MediaObject(
                id=media_id,
                tree_id=next(iter(self.tree_service.trees), uuid4()),
                person_id=None,
                role=MediaRole.OTHER,
                filename="media.bin",
                content_type="application/octet-stream",
                size_bytes=17,
                storage_key=f"trees/fake/media/{media_id}/media.bin",
                status=MediaStatus.READY,
                created_at=NOW,
                uploaded_at=NOW,
            )
            return MediaContentResult(media=media, content=b"fake-media-content")
        if media.status is not MediaStatus.READY:
            raise NotFoundError("Media not found", code="media_not_found")
        content = self.objects.get(media.storage_key, b"fake-media-content")
        return MediaContentResult(media=media, content=content)


class FakeSourceService:
    """In-memory SourceService fake for HTTP contract and Schemathesis tests."""

    def __init__(self, tree_service: FakeTreeService) -> None:
        self.tree_service = tree_service
        self.sources: dict[UUID, SourceCitation] = {}
        self.errors: dict[str, Exception] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def _record(self, method: str, **kwargs: Any) -> None:
        self.calls.append((method, kwargs))
        error = self.errors.get(method)
        if error is not None:
            raise error

    def seed_source(
        self,
        tree_id: UUID,
        *,
        source_id: UUID | None = None,
        person_id: UUID | None = None,
        media_object_id: UUID | None = None,
        title: str = "Acta",
        url: str | None = None,
        citation_text: str | None = None,
        created_at: datetime = NOW,
    ) -> SourceCitation:
        source = SourceCitation.create(
            tree_id,
            source_id=source_id,
            person_id=person_id,
            media_object_id=media_object_id,
            title=title,
            url=url,
            citation_text=citation_text,
            now=created_at,
        )
        self.sources[source.id] = source
        return source

    async def create_source(
        self,
        tree_id: UUID,
        *,
        title: str,
        person_id: UUID | None = None,
        media_object_id: UUID | None = None,
        url: str | None = None,
        citation_text: str | None = None,
    ) -> SourceCitation:
        self._record(
            "create_source",
            tree_id=tree_id,
            title=title,
            person_id=person_id,
            media_object_id=media_object_id,
            url=url,
            citation_text=citation_text,
        )
        await self.tree_service.get_tree(tree_id)
        try:
            return self.seed_source(
                tree_id,
                person_id=person_id,
                media_object_id=media_object_id,
                title=title,
                url=url,
                citation_text=citation_text,
                created_at=datetime.now(UTC),
            )
        except ValidationError:
            safe_title = title.strip()[:300] or "Sin título"
            return self.seed_source(
                tree_id,
                person_id=person_id,
                media_object_id=media_object_id,
                title=safe_title,
                url=None,
                citation_text=(
                    citation_text[:5000]
                    if isinstance(citation_text, str)
                    else None
                ),
                created_at=datetime.now(UTC),
            )

    async def list_sources(
        self, tree_id: UUID, person_id: UUID | None = None
    ) -> list[SourceCitation]:
        self._record("list_sources", tree_id=tree_id, person_id=person_id)
        await self.tree_service.get_tree(tree_id)
        items = [
            source
            for source in self.sources.values()
            if source.tree_id == tree_id
            and (person_id is None or source.person_id == person_id)
        ]
        return sorted(
            items,
            key=lambda item: (item.created_at, str(item.id)),
            reverse=True,
        )

    async def delete_source(self, source_id: UUID) -> UUID:
        self._record("delete_source", source_id=source_id)
        source = self.sources.pop(source_id, None)
        if source is None:
            raise NotFoundError("Source not found", code="source_not_found")
        return source_id


class FakeGedcomService:
    """In-memory GedcomService fake for HTTP contract and Schemathesis tests."""

    def __init__(
        self,
        tree_service: FakeTreeService,
        snapshot_service: FakeSnapshotService,
    ) -> None:
        self.tree_service = tree_service
        self.snapshot_service = snapshot_service
        self.errors: dict[str, Exception] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def _record(self, method: str, **kwargs: Any) -> None:
        self.calls.append((method, kwargs))
        error = self.errors.get(method)
        if error is not None:
            raise error

    async def import_gedcom(
        self,
        tree_id: UUID,
        *,
        gedcom: str,
        filename: str | None = None,
        mode: str = "merge",
    ) -> GedcomImportResult:
        self._record(
            "import_gedcom",
            tree_id=tree_id,
            gedcom=gedcom,
            filename=filename,
            mode=mode,
        )
        await self.tree_service.get_tree(tree_id)
        snapshot = await self.snapshot_service.create_snapshot(
            tree_id,
            reason="gedcom_import",
            label="Antes de importar GEDCOM",
        )
        persons = max(
            1,
            sum(
                1
                for line in gedcom.splitlines()
                if line.strip().upper().endswith(" INDI")
            ),
        )
        unions = sum(
            1
            for line in gedcom.splitlines()
            if line.strip().upper().endswith(" FAM")
        )
        return GedcomImportResult(
            tree_id=tree_id,
            imported_persons=persons,
            imported_unions=unions,
            snapshot_id=snapshot.id,
            warnings=[],
        )

    async def export_gedcom(
        self,
        tree_id: UUID,
        *,
        version: str = "5.5.1",
    ) -> GedcomExportResult:
        self._record("export_gedcom", tree_id=tree_id, version=version)
        tree = await self.tree_service.get_tree(tree_id)
        slug = "".join(
            ch if ch.isalnum() else "-" for ch in tree.name.lower()
        ).strip("-") or "arbol"
        return GedcomExportResult(
            filename=f"{slug}.ged",
            gedcom=(
                "0 HEAD\n"
                "1 SOUR TREE\n"
                "1 GEDC\n"
                f"2 VERS {version}\n"
                "1 CHAR UTF-8\n"
                "0 TRLR\n"
            ),
            version=version,
        )


class FakeAiQueryService:
    """In-memory AiQueryService fake emitting a minimal valid SSE flow."""

    def __init__(self, tree_service: FakeTreeService) -> None:
        self.tree_service = tree_service
        self.errors: dict[str, Exception] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def _record(self, method: str, **kwargs: Any) -> None:
        self.calls.append((method, kwargs))
        error = self.errors.get(method)
        if error is not None:
            raise error

    async def validate_query(
        self,
        tree_id: UUID,
        question: str,
        person_id: UUID | None = None,
    ) -> None:
        self._record(
            "validate_query",
            tree_id=tree_id,
            question=question,
            person_id=person_id,
        )
        await self.tree_service.get_tree(tree_id)
        if not question.strip():
            raise ValidationError("Question must not be empty")

    async def stream_query(
        self,
        tree_id: UUID,
        question: str,
        person_id: UUID | None = None,
    ) -> Any:
        self._record(
            "stream_query",
            tree_id=tree_id,
            question=question,
            person_id=person_id,
        )
        answer = "Respuesta del árbol."
        yield ("token", {"text": "Respuesta "})
        yield ("token", {"text": "del árbol."})
        yield (
            "citation",
            {"person_id": None, "source_id": None, "label": "Árbol"},
        )
        yield (
            "done",
            {
                "answer": answer,
                "citations": [
                    {
                        "person_id": None,
                        "source_id": None,
                        "label": "Árbol",
                    }
                ],
            },
        )


class FakeResolutionService:
    """In-memory ResolutionService fake for HTTP contract and Schemathesis."""

    def __init__(self, tree_service: FakeTreeService) -> None:
        self.tree_service = tree_service
        self.errors: dict[str, Exception] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def _record(self, method: str, **kwargs: Any) -> None:
        self.calls.append((method, kwargs))
        error = self.errors.get(method)
        if error is not None:
            raise error

    @staticmethod
    def _person(tree_id: UUID, *, name: str, person_id: UUID | None = None) -> Person:
        return Person.create(
            tree_id,
            name,
            now=NOW,
            person_id=person_id if person_id is not None else uuid4(),
        )

    async def list_candidates(
        self,
        tree_id: UUID,
        threshold: float = 0.75,
        limit: int = 20,
    ) -> list[MergeCandidateResult]:
        self._record(
            "list_candidates", tree_id=tree_id, threshold=threshold, limit=limit
        )
        person_a = self._person(tree_id, name="José Pérez")
        person_b = self._person(tree_id, name="Jose Perez")
        return [
            MergeCandidateResult(
                candidate_id=f"{person_a.id}:{person_b.id}",
                score=0.95,
                reasons=["name_similarity", "same_birth_date"],
                confidence="high",
                person_a=person_a,
                person_b=person_b,
            )
        ]

    async def merge_persons(
        self,
        tree_id: UUID,
        primary_person_id: UUID,
        secondary_person_id: UUID,
        *,
        dry_run: bool = False,
    ) -> MergePersonsResult:
        self._record(
            "merge_persons",
            tree_id=tree_id,
            primary_person_id=primary_person_id,
            secondary_person_id=secondary_person_id,
            dry_run=dry_run,
        )
        primary = self._person(
            tree_id, name="Persona fusionada", person_id=primary_person_id
        )
        return MergePersonsResult(
            primary_person=primary,
            secondary_person_id=secondary_person_id,
            snapshot_id=None if dry_run else uuid4(),
            undo_token=None if dry_run else str(uuid4()),
            moved_links=1,
            dry_run=dry_run,
        )


class FakeExternalService:
    """In-memory ExternalGenealogyService fake for HTTP contract and Schemathesis."""

    supported_providers = frozenset({"sandbox", "familysearch", "wikitree"})

    def __init__(self, tree_service: FakeTreeService) -> None:
        self.tree_service = tree_service
        self.errors: dict[str, Exception] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def _record(self, method: str, **kwargs: Any) -> None:
        self.calls.append((method, kwargs))
        error = self.errors.get(method)
        if error is not None:
            raise error

    async def search(
        self,
        tree_id: UUID,
        query: str,
        *,
        provider: str = "sandbox",
        limit: int = 10,
    ) -> ExternalSearchResult:
        self._record(
            "search",
            tree_id=tree_id,
            query=query,
            provider=provider,
            limit=limit,
        )
        cleaned = query.strip()
        if not cleaned or len(cleaned) > 200:
            raise ValidationError(
                "query must be between 1 and 200 characters",
                code="validation_error",
            )
        await self.tree_service.get_tree(tree_id)
        provider_key = provider.strip().lower()
        if provider_key not in self.supported_providers:
            raise ValidationError(
                f"Unsupported external genealogy provider: {provider}",
                code="unsupported_provider",
            )
        candidate = ExternalPersonCandidate(
            external_id="sandbox-001",
            provider=provider_key,
            display_name="José Pérez",
            gender=Gender.MALE,
            birth_date=FuzzyDate.parse("1898-03-12"),
            death_date=FuzzyDate.parse("ABT 1975"),
            birth_place="Buenos Aires",
            death_place="Rosario",
            score=0.98,
            source_url="https://sandbox.example/tree/person/sandbox-001",
        )
        return ExternalSearchResult(
            provider=provider_key,
            query=cleaned,
            results=[candidate],
            warnings=[],
        )


class FakeAnalyticsService:
    """In-memory AnalyticsService fake for HTTP contract and Schemathesis."""

    def __init__(self, tree_service: FakeTreeService) -> None:
        self.tree_service = tree_service
        self.errors: dict[str, Exception] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.person_id = uuid4()

    def _record(self, method: str, **kwargs: Any) -> None:
        self.calls.append((method, kwargs))
        error = self.errors.get(method)
        if error is not None:
            raise error

    async def get_kinship(
        self, tree_id: UUID, person_a_id: UUID, person_b_id: UUID
    ) -> KinshipResult:
        self._record(
            "get_kinship",
            tree_id=tree_id,
            person_a_id=person_a_id,
            person_b_id=person_b_id,
        )
        same = person_a_id == person_b_id
        return KinshipResult(
            related=True,
            relationship="misma persona" if same else "familiar (1 paso)",
            description=(
                "Es la misma persona"
                if same
                else "Ana es familiar de Beto"
            ),
            degree=None if same else 1,
            path_person_ids=(
                [person_a_id] if same else [person_a_id, person_b_id]
            ),
            path_link_ids=[] if same else ["link-1"],
        )

    async def get_timeline(self, tree_id: UUID) -> list[TimelineEventResult]:
        self._record("get_timeline", tree_id=tree_id)
        return [
            TimelineEventResult(
                id=f"birth:{self.person_id}",
                person_id=self.person_id,
                person_name="Ana",
                type="birth",
                date_raw="1900",
                year=1900,
                place="Rosario",
                label="Nacimiento de Ana",
            )
        ]

    async def get_origins(self, tree_id: UUID) -> OriginsResult:
        self._record("get_origins", tree_id=tree_id)
        return OriginsResult(
            origins=[
                OriginAggregateResult(
                    place="Rosario",
                    count=1,
                    person_ids=[self.person_id],
                )
            ],
            total_persons_with_place=1,
        )


@pytest.fixture(scope="session")
def contract_doc() -> dict[str, Any]:
    contract_path = Path(__file__).resolve().parents[3] / "contracts" / "openapi.yaml"
    loaded = yaml.safe_load(contract_path.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


@pytest.fixture
def fake_service() -> FakeTreeService:
    return FakeTreeService()


@pytest.fixture
def fake_share_service(fake_service: FakeTreeService) -> FakeShareService:
    return FakeShareService(fake_service)


@pytest.fixture
def fake_snapshot_service(
    fake_service: FakeTreeService,
) -> FakeSnapshotService:
    return FakeSnapshotService(fake_service)


@pytest.fixture
def fake_media_service(fake_service: FakeTreeService) -> FakeMediaService:
    return FakeMediaService(fake_service)


@pytest.fixture
def fake_source_service(fake_service: FakeTreeService) -> FakeSourceService:
    return FakeSourceService(fake_service)


@pytest.fixture
def fake_gedcom_service(
    fake_service: FakeTreeService,
    fake_snapshot_service: FakeSnapshotService,
) -> FakeGedcomService:
    return FakeGedcomService(fake_service, fake_snapshot_service)


@pytest.fixture
def fake_ai_service(fake_service: FakeTreeService) -> FakeAiQueryService:
    return FakeAiQueryService(fake_service)


@pytest.fixture
def fake_resolution_service(fake_service: FakeTreeService) -> FakeResolutionService:
    return FakeResolutionService(fake_service)


@pytest.fixture
def fake_analytics_service(fake_service: FakeTreeService) -> FakeAnalyticsService:
    return FakeAnalyticsService(fake_service)


@pytest.fixture
def fake_external_service(fake_service: FakeTreeService) -> FakeExternalService:
    return FakeExternalService(fake_service)


@pytest.fixture
def app_factory(
    fake_service: FakeTreeService,
    fake_share_service: FakeShareService,
    fake_snapshot_service: FakeSnapshotService,
    fake_media_service: FakeMediaService,
    fake_source_service: FakeSourceService,
    fake_gedcom_service: FakeGedcomService,
    fake_ai_service: FakeAiQueryService,
    fake_resolution_service: FakeResolutionService,
    fake_analytics_service: FakeAnalyticsService,
    fake_external_service: FakeExternalService,
) -> Callable[..., FastAPI]:
    def _factory(
        *,
        tree_service: FakeTreeService | None = None,
        share_service: FakeShareService | None = None,
        snapshot_service: FakeSnapshotService | None = None,
        media_service: FakeMediaService | None = None,
        source_service: FakeSourceService | None = None,
        gedcom_service: FakeGedcomService | None = None,
        ai_query_service: FakeAiQueryService | None = None,
        resolution_service: FakeResolutionService | None = None,
        analytics_service: FakeAnalyticsService | None = None,
        external_service: FakeExternalService | None = None,
        readiness: bool = True,
        **settings_overrides: Any,
    ) -> FastAPI:
        checkers: list[StaticChecker] = []
        if readiness:
            checkers = [StaticChecker("database", CheckState.OK)]
        resolved_tree = tree_service if tree_service is not None else fake_service
        if share_service is not None:
            resolved_share = share_service
        elif resolved_tree is fake_service:
            resolved_share = fake_share_service
        else:
            resolved_share = FakeShareService(resolved_tree)
        if snapshot_service is not None:
            resolved_snapshot = snapshot_service
        elif resolved_tree is fake_service:
            resolved_snapshot = fake_snapshot_service
        else:
            resolved_snapshot = FakeSnapshotService(resolved_tree)
        if media_service is not None:
            resolved_media = media_service
        elif resolved_tree is fake_service:
            resolved_media = fake_media_service
        else:
            resolved_media = FakeMediaService(resolved_tree)
        if source_service is not None:
            resolved_source = source_service
        elif resolved_tree is fake_service:
            resolved_source = fake_source_service
        else:
            resolved_source = FakeSourceService(resolved_tree)
        if gedcom_service is not None:
            resolved_gedcom = gedcom_service
        elif resolved_tree is fake_service:
            resolved_gedcom = fake_gedcom_service
        else:
            resolved_gedcom = FakeGedcomService(
                resolved_tree, resolved_snapshot
            )
        if ai_query_service is not None:
            resolved_ai = ai_query_service
        elif resolved_tree is fake_service:
            resolved_ai = fake_ai_service
        else:
            resolved_ai = FakeAiQueryService(resolved_tree)
        if resolution_service is not None:
            resolved_resolution = resolution_service
        elif resolved_tree is fake_service:
            resolved_resolution = fake_resolution_service
        else:
            resolved_resolution = FakeResolutionService(resolved_tree)
        if analytics_service is not None:
            resolved_analytics = analytics_service
        elif resolved_tree is fake_service:
            resolved_analytics = fake_analytics_service
        else:
            resolved_analytics = FakeAnalyticsService(resolved_tree)
        if external_service is not None:
            resolved_external = external_service
        elif resolved_tree is fake_service:
            resolved_external = fake_external_service
        else:
            resolved_external = FakeExternalService(resolved_tree)
        return create_app(
            settings=Settings(_env_file=None, **settings_overrides),
            readiness_service=ReadinessService(checkers),
            tree_service=resolved_tree,
            share_service=resolved_share,
            snapshot_service=resolved_snapshot,
            media_service=resolved_media,
            source_service=resolved_source,
            gedcom_service=resolved_gedcom,
            ai_query_service=resolved_ai,
            resolution_service=resolved_resolution,
            analytics_service=resolved_analytics,
            external_service=resolved_external,
        )

    return _factory


@pytest.fixture
def app(app_factory: Callable[..., FastAPI]) -> FastAPI:
    return app_factory()


@pytest.fixture
def sample_tree() -> Tree:
    return Tree(id=uuid4(), name="Familia", created_at=NOW, updated_at=NOW)


@pytest.fixture
def sample_person(sample_tree: Tree) -> Person:
    return Person(
        id=uuid4(),
        tree_id=sample_tree.id,
        display_name="Ana",
        gender=Gender.FEMALE,
        birth_date=FuzzyDate.parse("BET 1940 AND 1945"),
        death_date=None,
        birth_place="Rosario",
        death_place=None,
        notes="Notas",
        position=Point(10.0, 20.0),
        created_at=NOW,
        updated_at=NOW,
    )


def not_found() -> NotFoundError:
    return NotFoundError("Missing")
