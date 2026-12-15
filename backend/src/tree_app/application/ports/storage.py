"""Object-storage port used by media use cases (implemented by S3/MinIO)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable


class StorageError(Exception):
    """Base error raised by a media storage adapter."""


class StorageUnavailableError(StorageError):
    """The object storage backend cannot be reached or failed unexpectedly."""


class StorageObjectNotFoundError(StorageError):
    """The requested object key does not exist in storage."""


@runtime_checkable
class MediaStoragePort(Protocol):
    """Minimal S3-compatible object storage operations needed by Tree."""

    async def ensure_bucket(self) -> None:
        """Create the configured bucket if missing (idempotent)."""
        ...

    async def create_presigned_put_url(
        self,
        key: str,
        content_type: str,
        expires_in: int = 900,
    ) -> tuple[str, dict[str, str], datetime]:
        """Return (url, required headers, expires_at) for a browser PUT upload."""
        ...

    async def head_object(self, key: str) -> bool:
        """Return True if the object key exists in storage."""
        ...

    async def get_object(self, key: str) -> bytes:
        """Return the raw object bytes, raising if missing or unavailable."""
        ...
