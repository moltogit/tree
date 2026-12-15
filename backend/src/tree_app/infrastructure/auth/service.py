"""Share-link application service with privacy redaction."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tree_app.application.dto import (
    CreateLinkResult,
    DeleteLinkResult,
    DeletePersonResult,
    QuickCreateResult,
    SharedTreeResult,
    SubgraphView,
    UndoResult,
    UpdatePersonResult,
)
from tree_app.application.services.graph_service import TreeService
from tree_app.domain._common import utc_now
from tree_app.domain.entities.person import Person
from tree_app.domain.errors import (
    ForbiddenError,
    NotFoundError,
    ShareExpiredError,
    ShareRevokedError,
    ValidationError,
)
from tree_app.domain.security import (
    LivingPersonRedactionPolicy,
    ShareLink,
    ShareRole,
)
from tree_app.domain.value_objects.person_values import Point
from tree_app.infrastructure.auth.repository import ShareLinkRepository
from tree_app.infrastructure.auth.tokens import generate_share_token
from tree_app.infrastructure.config import Settings

MIN_EXPIRES_DAYS = 1
MAX_EXPIRES_DAYS = 3650
_MAX_TOKEN_GENERATION_ATTEMPTS = 5


class ShareService:
    """Use cases for managing and consuming share links.

    Privacy decision: when ``share.redact_living`` is true, every person
    returned through the public share API (shared tree read, quick-create and
    update responses) is passed through ``LivingPersonRedactionPolicy``. Data
    is still persisted in full in the tree; only the public representation is
    redacted.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        tree_service: TreeService,
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._tree_service = tree_service
        self._settings = settings

    def _policy(self) -> LivingPersonRedactionPolicy:
        return LivingPersonRedactionPolicy(age_years=self._settings.living_age_years)

    def _redact_for_share(self, person: Person, share: ShareLink) -> Person:
        if not share.redact_living:
            return person
        redacted, _ = self._policy().redact_person(person)
        return redacted

    @staticmethod
    def _validate_role(role: str) -> ShareRole:
        try:
            return ShareRole(role)
        except ValueError as exc:
            raise ValidationError("role must be viewer or editor") from exc

    def _resolve_expiry_days(self, expires_in_days: int | None) -> int | None:
        effective = expires_in_days
        if effective is None and self._settings.share_token_ttl_days > 0:
            effective = self._settings.share_token_ttl_days
        if effective is None:
            return None
        if (
            isinstance(effective, bool)
            or not isinstance(effective, int)
            or effective < MIN_EXPIRES_DAYS
            or effective > MAX_EXPIRES_DAYS
        ):
            raise ValidationError(
                f"expires_in_days must be between {MIN_EXPIRES_DAYS} "
                f"and {MAX_EXPIRES_DAYS}"
            )
        return effective

    async def _generate_unique_token(
        self, repository: ShareLinkRepository
    ) -> str:
        for _ in range(_MAX_TOKEN_GENERATION_ATTEMPTS):
            token = generate_share_token()
            if await repository.get_by_token(token) is None:
                return token
        raise ValidationError("Could not generate a unique share token")

    async def create_share(
        self,
        tree_id: UUID,
        *,
        role: str = "viewer",
        redact_living: bool = True,
        expires_in_days: int | None = None,
    ) -> ShareLink:
        """Create a share link with secure defaults (viewer + redaction)."""
        parsed_role = self._validate_role(role)
        ttl_days = self._resolve_expiry_days(expires_in_days)
        if not isinstance(redact_living, bool):
            raise ValidationError("redact_living must be a boolean")
        await self._tree_service.get_tree(tree_id)
        now = utc_now()
        expires_at = (
            now + timedelta(days=ttl_days) if ttl_days is not None else None
        )
        async with self._session_factory() as session:
            repository = ShareLinkRepository(session)
            token = await self._generate_unique_token(repository)
            share = ShareLink(
                id=uuid4(),
                tree_id=tree_id,
                token=token,
                role=parsed_role,
                redact_living=redact_living,
                created_at=now,
                expires_at=expires_at,
            )
            await repository.add(share)
            await session.commit()
            return share

    async def list_shares(self, tree_id: UUID) -> list[ShareLink]:
        await self._tree_service.get_tree(tree_id)
        async with self._session_factory() as session:
            repository = ShareLinkRepository(session)
            return await repository.list_by_tree(tree_id)

    async def revoke_share(self, tree_id: UUID, share_id: UUID) -> ShareLink:
        async with self._session_factory() as session:
            repository = ShareLinkRepository(session)
            share = await repository.get(share_id)
            if share is None or share.tree_id != tree_id:
                raise NotFoundError("Share link not found", code="share_not_found")
            if share.revoked_at is not None:
                return share
            await self._tree_service.get_tree(tree_id)
            revoked = replace(share, revoked_at=utc_now())
            await repository.save(revoked)
            await session.commit()
            return revoked

    async def resolve_active_share(
        self, token: str, *, require_editor: bool = False
    ) -> ShareLink:
        if not isinstance(token, str) or not token.strip() or len(token) > 128:
            raise NotFoundError("Share link not found", code="share_not_found")
        async with self._session_factory() as session:
            repository = ShareLinkRepository(session)
            share = await repository.get_by_token(token)
        if share is None:
            raise NotFoundError("Share link not found", code="share_not_found")
        if share.revoked_at is not None:
            raise ShareRevokedError(
                "Share link has been revoked", code="share_revoked"
            )
        now = utc_now()
        if share.expires_at is not None and share.expires_at <= now:
            raise ShareExpiredError(
                "Share link has expired", code="share_expired"
            )
        if require_editor and share.role is not ShareRole.EDITOR:
            raise ForbiddenError("Editor role required", code="forbidden")
        return share

    async def get_shared_tree(self, token: str) -> SharedTreeResult:
        share = await self.resolve_active_share(token)
        subgraph = await self._tree_service.get_subgraph(share.tree_id)
        redacted_ids: list[UUID] = []
        if share.redact_living:
            persons, redacted_ids = self._policy().redact_persons(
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

    async def _require_shared_person(
        self, share: ShareLink, person_id: UUID
    ) -> Person:
        person = await self._tree_service.get_person(person_id)
        if person.tree_id != share.tree_id:
            raise NotFoundError("Person not found")
        return person

    async def quick_create_shared_person(
        self,
        token: str,
        *,
        display_name: str | None = None,
        position: Point | None = None,
        relative_to_person_id: UUID | None = None,
        relation_kind: str | None = None,
    ) -> QuickCreateResult:
        share = await self.resolve_active_share(token, require_editor=True)
        result = await self._tree_service.quick_create_person(
            share.tree_id,
            display_name=display_name,
            position=position,
            relative_to_person_id=relative_to_person_id,
            relation_kind=relation_kind,
        )
        person = self._redact_for_share(result.person, share)
        return QuickCreateResult(
            person=person,
            links=result.links,
            union=result.union,
            undo_token=result.undo_token,
        )

    async def update_shared_person(
        self,
        token: str,
        person_id: UUID,
        changes: Mapping[str, object],
    ) -> UpdatePersonResult:
        share = await self.resolve_active_share(token, require_editor=True)
        await self._require_shared_person(share, person_id)
        result = await self._tree_service.update_person(person_id, changes)
        person = self._redact_for_share(result.person, share)
        return UpdatePersonResult(person=person, undo_token=result.undo_token)

    async def delete_shared_person(
        self, token: str, person_id: UUID
    ) -> DeletePersonResult:
        share = await self.resolve_active_share(token, require_editor=True)
        await self._require_shared_person(share, person_id)
        return await self._tree_service.delete_person(person_id)

    async def create_shared_link(
        self,
        token: str,
        *,
        kind: str,
        person_id: UUID,
        other_person_id: UUID,
    ) -> CreateLinkResult:
        share = await self.resolve_active_share(token, require_editor=True)
        return await self._tree_service.create_link(
            share.tree_id,
            kind=kind,
            person_id=person_id,
            other_person_id=other_person_id,
        )

    async def delete_shared_link(
        self, token: str, link_id: str
    ) -> DeleteLinkResult:
        share = await self.resolve_active_share(token, require_editor=True)
        return await self._tree_service.delete_link(share.tree_id, link_id)

    async def undo_shared_operation(
        self, token: str, undo_token: str
    ) -> UndoResult:
        share = await self.resolve_active_share(token, require_editor=True)
        return await self._tree_service.undo(share.tree_id, undo_token)
