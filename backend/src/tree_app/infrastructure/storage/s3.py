"""S3/MinIO adapter for the MediaStoragePort (boto3, non-blocking)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3  # type: ignore[import-untyped]
from botocore.config import Config  # type: ignore[import-untyped]

from tree_app.application.ports.storage import (
    StorageObjectNotFoundError,
    StorageUnavailableError,
)
from tree_app.infrastructure.config import Settings

_MISSING_OBJECT_CODES = frozenset({"404", "NoSuchKey", "NotFound"})
_MISSING_BUCKET_CODES = frozenset({"404", "NoSuchBucket", "NotFound"})
_ALREADY_EXISTS_CODES = frozenset({"BucketAlreadyOwnedByYou", "BucketAlreadyExists"})


def _error_details(exc: Exception) -> tuple[str, int | None]:
    """Extract (code, http_status) from a botocore ClientError-like exception."""
    response = getattr(exc, "response", None)
    if not isinstance(response, dict):
        return "", None
    error = response.get("Error")
    code = ""
    if isinstance(error, dict):
        raw_code = error.get("Code")
        if raw_code is not None:
            code = str(raw_code)
    metadata = response.get("ResponseMetadata")
    status: int | None = None
    if isinstance(metadata, dict):
        raw_status = metadata.get("HTTPStatusCode")
        if isinstance(raw_status, int):
            status = raw_status
    return code, status


class S3MediaStorage:
    """MediaStoragePort backed by an S3-compatible service (MinIO/Silo).

    Two boto3 clients are created lazily (never at construction/import time):
    an internal client talking to ``s3_endpoint`` for server-side operations,
    and a public client talking to ``s3_public_endpoint`` for presigned URLs
    that the browser can reach.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        client_factory: Callable[..., Any] | None = None,
    ) -> None:
        self._settings = settings
        self._client_factory = client_factory
        self._internal_client: Any | None = None
        self._public_client: Any | None = None
        self._bucket_ensured = False
        self._ensure_lock: asyncio.Lock | None = None

    @property
    def bucket(self) -> str:
        return self._settings.s3_bucket

    def _build_client(self, endpoint_url: str) -> Any:
        factory = self._client_factory
        if factory is None:
            factory = boto3.client
        config = Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
        )
        return factory(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=self._settings.s3_access_key,
            aws_secret_access_key=self._settings.s3_secret_key,
            region_name=self._settings.s3_region,
            use_ssl=self._settings.s3_use_ssl,
            config=config,
        )

    def _internal(self) -> Any:
        if self._internal_client is None:
            try:
                self._internal_client = self._build_client(self._settings.s3_endpoint)
            except Exception as exc:  # pragma: no cover - client init failure
                raise StorageUnavailableError(
                    "Could not initialize internal object storage client"
                ) from exc
        return self._internal_client

    def _public(self) -> Any:
        if self._public_client is None:
            try:
                self._public_client = self._build_client(
                    self._settings.s3_public_endpoint
                )
            except Exception as exc:  # pragma: no cover - client init failure
                raise StorageUnavailableError(
                    "Could not initialize public object storage client"
                ) from exc
        return self._public_client

    def _ensure_bucket_sync(self) -> None:
        client = self._internal()
        try:
            client.head_bucket(Bucket=self.bucket)
            return
        except Exception as exc:
            code, status = _error_details(exc)
            if code not in _MISSING_BUCKET_CODES and status != 404:
                raise StorageUnavailableError(
                    "Object storage is unavailable while checking the bucket"
                ) from exc

        params: dict[str, Any] = {"Bucket": self.bucket}
        region = self._settings.s3_region
        if region and region != "us-east-1":
            params["CreateBucketConfiguration"] = {"LocationConstraint": region}
        try:
            client.create_bucket(**params)
        except Exception as exc:
            code, _ = _error_details(exc)
            if code in _ALREADY_EXISTS_CODES:
                return
            raise StorageUnavailableError(
                "Object storage is unavailable while creating the bucket"
            ) from exc

    async def ensure_bucket(self) -> None:
        if self._bucket_ensured:
            return
        if self._ensure_lock is None:
            self._ensure_lock = asyncio.Lock()
        async with self._ensure_lock:
            if self._bucket_ensured:
                return
            await asyncio.to_thread(self._ensure_bucket_sync)
            self._bucket_ensured = True

    async def create_presigned_put_url(
        self,
        key: str,
        content_type: str,
        expires_in: int = 900,
    ) -> tuple[str, dict[str, str], datetime]:
        if expires_in <= 0:
            raise StorageUnavailableError("Presigned URL expiry must be positive")

        def _presign() -> str:
            client = self._public()
            try:
                url = client.generate_presigned_url(
                    "put_object",
                    Params={
                        "Bucket": self.bucket,
                        "Key": key,
                        "ContentType": content_type,
                    },
                    ExpiresIn=expires_in,
                    HttpMethod="PUT",
                )
            except Exception as exc:
                raise StorageUnavailableError(
                    "Object storage could not sign the upload URL"
                ) from exc
            if not isinstance(url, str) or not url:
                raise StorageUnavailableError(
                    "Object storage returned an empty upload URL"
                )
            return url

        url = await asyncio.to_thread(_presign)
        now = datetime.now(UTC)
        expires_at = now + timedelta(seconds=expires_in)
        return url, {"Content-Type": content_type}, expires_at

    async def head_object(self, key: str) -> bool:
        def _head() -> bool:
            client = self._internal()
            try:
                client.head_object(Bucket=self.bucket, Key=key)
            except Exception as exc:
                code, status = _error_details(exc)
                if code in _MISSING_OBJECT_CODES or status == 404:
                    return False
                raise StorageUnavailableError(
                    "Object storage is unavailable while checking an object"
                ) from exc
            return True

        return await asyncio.to_thread(_head)

    async def get_object(self, key: str) -> bytes:
        def _get() -> bytes:
            client = self._internal()
            try:
                response = client.get_object(Bucket=self.bucket, Key=key)
                body = response["Body"]
                try:
                    data = body.read()
                finally:
                    close = getattr(body, "close", None)
                    if callable(close):
                        close()
            except Exception as exc:
                code, status = _error_details(exc)
                if code in _MISSING_OBJECT_CODES or status == 404:
                    raise StorageObjectNotFoundError(
                        "Object does not exist in storage"
                    ) from exc
                raise StorageUnavailableError(
                    "Object storage is unavailable while reading an object"
                ) from exc
            if isinstance(data, bytes):
                return data
            if isinstance(data, bytearray):
                return bytes(data)
            return bytes(data)

        return await asyncio.to_thread(_get)


def build_media_storage(settings: Settings) -> S3MediaStorage:
    """Construct a lazy S3/MinIO storage adapter (no network I/O)."""
    return S3MediaStorage(settings)


# Friendly alias for callers that prefer the shorter adapter name.
S3Storage = S3MediaStorage
