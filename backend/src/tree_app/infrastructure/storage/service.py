"""Media use cases: presigned upload tickets, completion, listing and download."""

from __future__ import annotations

from typing import Final
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tree_app.application.dto import MediaContentResult, MediaUploadTicketResult
from tree_app.application.ports.storage import (
    MediaStoragePort,
    StorageObjectNotFoundError,
)
from tree_app.application.services.graph_service import TreeService
from tree_app.domain._common import utc_now
from tree_app.domain.errors import (
    ConflictError,
    NotFoundError,
    TreeMismatchError,
    ValidationError,
)
from tree_app.domain.sources import (
    MediaObject,
    MediaRole,
    MediaStatus,
    default_role_for_content_type,
    sanitize_filename,
    validate_media_content_type,
    validate_media_size,
)
from tree_app.domain.sources.media import MAX_FILENAME_LENGTH
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.models import MediaObjectModel

PRESIGNED_EXPIRES_IN = 900


class _UnsetType:
    """Sentinel to distinguish an omitted argument from explicit ``null``."""

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return "UNSET"


UNSET: Final = _UnsetType()


def _coerce_role(value: object) -> MediaRole:
    if isinstance(value, MediaRole):
        return value
    if isinstance(value, str):
        try:
            return MediaRole(value)
        except ValueError as exc:
            raise ValidationError(
                f"Invalid media role: {value!r}", code="invalid_media_role"
            ) from exc
    raise ValidationError(
        f"Invalid media role: {value!r}", code="invalid_media_role"
    )


def media_from_row(row: MediaObjectModel) -> MediaObject:
    """Rehydrate a domain MediaObject from a SQLAlchemy row."""
    return MediaObject(
        id=row.id,
        tree_id=row.tree_id,
        person_id=row.person_id,
        role=MediaRole(row.role),
        filename=row.filename,
        content_type=row.content_type,
        size_bytes=row.size_bytes,
        storage_key=row.storage_key,
        status=MediaStatus(row.status),
        created_at=row.created_at,
        uploaded_at=row.uploaded_at,
    )


class MediaService:
    """Application use cases for uploads and media metadata."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        storage: MediaStoragePort,
        tree_service: TreeService,
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._storage = storage
        self._tree_service = tree_service
        self._settings = settings

    async def _require_person_in_tree(
        self, tree_id: UUID, person_id: UUID
    ) -> UUID:
        person = await self._tree_service.get_person(person_id)
        if person.tree_id != tree_id:
            raise TreeMismatchError("Person does not belong to tree")
        return person.id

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
        """Validate an upload, persist a pending object and sign a PUT URL."""
        await self._tree_service.get_tree(tree_id)
        if (
            not isinstance(filename, str)
            or not filename.strip()
            or len(filename) > MAX_FILENAME_LENGTH
        ):
            raise ValidationError(
                "Media filename must be between 1 and "
                f"{MAX_FILENAME_LENGTH} characters",
                code="invalid_filename",
            )
        safe_name = sanitize_filename(filename)
        normalized_type = validate_media_content_type(
            content_type, allowed_types=self._settings.media_allowed_types
        )
        validated_size = validate_media_size(
            size_bytes, max_bytes=self._settings.media_max_bytes
        )
        if person_id is not None:
            await self._require_person_in_tree(tree_id, person_id)
        resolved_role = (
            default_role_for_content_type(normalized_type)
            if role is None
            else _coerce_role(role)
        )
        now = utc_now()
        media_id = uuid4()
        storage_key = f"trees/{tree_id}/media/{media_id}/{safe_name}"
        media = MediaObject(
            id=media_id,
            tree_id=tree_id,
            person_id=person_id,
            role=resolved_role,
            filename=safe_name,
            content_type=normalized_type,
            size_bytes=validated_size,
            storage_key=storage_key,
            status=MediaStatus.PENDING,
            created_at=now,
            uploaded_at=None,
        )

        async with self._session_factory() as session:
            try:
                session.add(
                    MediaObjectModel(
                        id=media.id,
                        tree_id=media.tree_id,
                        person_id=media.person_id,
                        role=media.role.value,
                        filename=media.filename,
                        content_type=media.content_type,
                        size_bytes=media.size_bytes,
                        storage_key=media.storage_key,
                        status=media.status.value,
                        created_at=media.created_at,
                        uploaded_at=None,
                    )
                )
                await session.flush()
                await self._storage.ensure_bucket()
                upload_url, headers, expires_at = (
                    await self._storage.create_presigned_put_url(
                        storage_key,
                        normalized_type,
                        expires_in=PRESIGNED_EXPIRES_IN,
                    )
                )
                await session.commit()
            except Exception:
                await session.rollback()
                raise
        return MediaUploadTicketResult(
            media_id=media.id,
            upload_url=upload_url,
            method="PUT",
            headers=headers,
            expires_at=expires_at,
        )

    async def complete_upload(
        self,
        tree_id: UUID,
        media_id: UUID,
        *,
        person_id: UUID | _UnsetType | None = UNSET,
        role: MediaRole | str | _UnsetType = UNSET,
    ) -> MediaObject:
        """Confirm the upload exists in storage and mark the media ready."""
        async with self._session_factory() as session:
            try:
                row = await session.scalar(
                    select(MediaObjectModel).where(
                        MediaObjectModel.id == media_id,
                        MediaObjectModel.tree_id == tree_id,
                    )
                )
                if row is None:
                    raise NotFoundError(
                        "Media not found", code="media_not_found"
                    )

                if isinstance(person_id, _UnsetType):
                    target_person_id = row.person_id
                    if target_person_id is not None:
                        await self._require_person_in_tree(
                            tree_id, target_person_id
                        )
                elif person_id is None:
                    target_person_id = None
                else:
                    target_person_id = await self._require_person_in_tree(
                        tree_id, person_id
                    )

                if isinstance(role, _UnsetType):
                    target_role = MediaRole(row.role)
                else:
                    target_role = _coerce_role(role)

                if row.status != MediaStatus.READY.value:
                    exists = await self._storage.head_object(row.storage_key)
                    if not exists:
                        raise ConflictError(
                            "Media object has not been uploaded",
                            code="media_not_uploaded",
                        )
                    row.status = MediaStatus.READY.value
                    row.uploaded_at = utc_now()
                elif row.uploaded_at is None:
                    row.uploaded_at = utc_now()

                row.person_id = target_person_id
                row.role = target_role.value
                await session.commit()
            except Exception:
                await session.rollback()
                raise
            return media_from_row(row)

    async def list_media(
        self, tree_id: UUID, person_id: UUID | None = None
    ) -> list[MediaObject]:
        """List ready media of a tree (optionally filtered by person)."""
        await self._tree_service.get_tree(tree_id)
        async with self._session_factory() as session:
            statement = select(MediaObjectModel).where(
                MediaObjectModel.tree_id == tree_id,
                MediaObjectModel.status == MediaStatus.READY.value,
            )
            if person_id is not None:
                statement = statement.where(
                    MediaObjectModel.person_id == person_id
                )
            statement = statement.order_by(
                MediaObjectModel.created_at.desc(),
                MediaObjectModel.id.desc(),
            )
            result = await session.scalars(statement)
            return [media_from_row(row) for row in result.all()]

    async def get_media_content(self, media_id: UUID) -> MediaContentResult:
        """Return metadata and raw bytes for a ready media object."""
        async with self._session_factory() as session:
            row = await session.scalar(
                select(MediaObjectModel).where(
                    MediaObjectModel.id == media_id,
                    MediaObjectModel.status == MediaStatus.READY.value,
                )
            )
            if row is None:
                raise NotFoundError("Media not found", code="media_not_found")
            media = media_from_row(row)
        try:
            content = await self._storage.get_object(media.storage_key)
        except StorageObjectNotFoundError as exc:
            raise NotFoundError(
                "Media content not found", code="media_content_not_found"
            ) from exc
        return MediaContentResult(media=media, content=content)


# Re-exported here for convenience alongside MediaService.
from tree_app.infrastructure.storage.sources import (  # noqa: E402
    SourceService as SourceService,
)
from tree_app.infrastructure.storage.sources import (  # noqa: E402
    SourcesService as SourcesService,
)
