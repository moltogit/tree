"""SQLAlchemy repository for share links."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tree_app.domain.security import ShareLink, ShareRole
from tree_app.infrastructure.db.models import ShareLinkModel


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _to_domain(row: ShareLinkModel) -> ShareLink:
    return ShareLink(
        id=row.id,
        tree_id=row.tree_id,
        token=row.token,
        role=ShareRole(row.role),
        redact_living=row.redact_living,
        created_at=_ensure_utc(row.created_at),
        expires_at=(
            _ensure_utc(row.expires_at) if row.expires_at is not None else None
        ),
        revoked_at=(
            _ensure_utc(row.revoked_at) if row.revoked_at is not None else None
        ),
    )


def _write_fields(row: ShareLinkModel, link: ShareLink) -> None:
    row.tree_id = link.tree_id
    row.token = link.token
    row.role = link.role.value
    row.redact_living = link.redact_living
    row.created_at = _ensure_utc(link.created_at)
    row.expires_at = (
        _ensure_utc(link.expires_at) if link.expires_at is not None else None
    )
    row.revoked_at = (
        _ensure_utc(link.revoked_at) if link.revoked_at is not None else None
    )


class ShareLinkRepository:
    """Persistence adapter scoped to one AsyncSession."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, link: ShareLink) -> None:
        row = ShareLinkModel(
            id=link.id,
            tree_id=link.tree_id,
            token=link.token,
            role=link.role.value,
            redact_living=link.redact_living,
            created_at=_ensure_utc(link.created_at),
            expires_at=(
                _ensure_utc(link.expires_at)
                if link.expires_at is not None
                else None
            ),
            revoked_at=(
                _ensure_utc(link.revoked_at)
                if link.revoked_at is not None
                else None
            ),
        )
        self._session.add(row)
        await self._session.flush()

    async def get(self, share_id: UUID) -> ShareLink | None:
        row = await self._session.get(ShareLinkModel, share_id)
        return _to_domain(row) if row is not None else None

    async def get_by_token(self, token: str) -> ShareLink | None:
        row = await self._session.scalar(
            select(ShareLinkModel).where(ShareLinkModel.token == token)
        )
        return _to_domain(row) if row is not None else None

    async def list_by_tree(self, tree_id: UUID) -> list[ShareLink]:
        result = await self._session.scalars(
            select(ShareLinkModel)
            .where(ShareLinkModel.tree_id == tree_id)
            .order_by(
                ShareLinkModel.created_at.desc(), ShareLinkModel.id.desc()
            )
        )
        return [_to_domain(row) for row in result.all()]

    async def save(self, link: ShareLink) -> None:
        row = await self._session.get(ShareLinkModel, link.id)
        if row is None:
            row = ShareLinkModel(
                id=link.id,
                tree_id=link.tree_id,
                token=link.token,
                role=link.role.value,
                redact_living=link.redact_living,
                created_at=_ensure_utc(link.created_at),
                expires_at=(
                    _ensure_utc(link.expires_at)
                    if link.expires_at is not None
                    else None
                ),
                revoked_at=(
                    _ensure_utc(link.revoked_at)
                    if link.revoked_at is not None
                    else None
                ),
            )
            self._session.add(row)
        _write_fields(row, link)
        await self._session.flush()
