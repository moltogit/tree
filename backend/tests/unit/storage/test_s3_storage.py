"""Unit tests for the boto3 S3/MinIO storage adapter (fully mocked, no network)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tree_app.application.ports.storage import (
    StorageObjectNotFoundError,
    StorageUnavailableError,
)
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.storage.s3 import S3MediaStorage, build_media_storage


class FakeClientError(Exception):
    def __init__(self, code: str, status: int) -> None:
        super().__init__(code)
        self.response = {
            "Error": {"Code": code},
            "ResponseMetadata": {"HTTPStatusCode": status},
        }


class FakeBody:
    def __init__(self, data: bytes) -> None:
        self._data = data
        self.closed = False

    def read(self) -> bytes:
        return self._data

    def close(self) -> None:
        self.closed = True


class FakeS3Client:
    def __init__(self, name: str) -> None:
        self.name = name
        self.head_bucket_calls: list[dict[str, Any]] = []
        self.create_bucket_calls: list[dict[str, Any]] = []
        self.head_object_calls: list[dict[str, Any]] = []
        self.get_object_calls: list[dict[str, Any]] = []
        self.presign_calls: list[dict[str, Any]] = []
        self.head_bucket_error: Exception | None = None
        self.create_bucket_error: Exception | None = None
        self.head_object_error: Exception | None = None
        self.get_object_error: Exception | None = None
        self.object_data = b"hello"
        self.presign_error: Exception | None = None
        self.last_body: FakeBody | None = None

    def head_bucket(self, **kwargs: Any) -> dict[str, Any]:
        self.head_bucket_calls.append(kwargs)
        if self.head_bucket_error is not None:
            raise self.head_bucket_error
        return {}

    def create_bucket(self, **kwargs: Any) -> dict[str, Any]:
        self.create_bucket_calls.append(kwargs)
        if self.create_bucket_error is not None:
            raise self.create_bucket_error
        return {}

    def head_object(self, **kwargs: Any) -> dict[str, Any]:
        self.head_object_calls.append(kwargs)
        if self.head_object_error is not None:
            raise self.head_object_error
        return {}

    def get_object(self, **kwargs: Any) -> dict[str, Any]:
        self.get_object_calls.append(kwargs)
        if self.get_object_error is not None:
            raise self.get_object_error
        self.last_body = FakeBody(self.object_data)
        return {"Body": self.last_body}

    def generate_presigned_url(self, method: str, **kwargs: Any) -> str:
        self.presign_calls.append({"method": method, **kwargs})
        if self.presign_error is not None:
            raise self.presign_error
        return (
            "http://localhost:9000/tree-media/"
            f"{kwargs['Params']['Key']}?X-Amz-Signature=fake"
        )


class FakeClientFactory:
    def __init__(self, internal: FakeS3Client, public: FakeS3Client) -> None:
        self.internal = internal
        self.public = public
        self.calls: list[dict[str, Any]] = []

    def __call__(self, service: str, **kwargs: Any) -> FakeS3Client:
        self.calls.append({"service": service, **kwargs})
        if kwargs["endpoint_url"] == "http://minio:9000":
            return self.internal
        return self.public


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        s3_endpoint="http://minio:9000",
        s3_public_endpoint="http://localhost:9000",
        s3_access_key="key",
        s3_secret_key="secret",
        s3_bucket="tree-media",
        s3_region="us-east-1",
        s3_use_ssl=False,
    )


def _storage() -> tuple[S3MediaStorage, FakeS3Client, FakeS3Client, FakeClientFactory]:
    internal = FakeS3Client("internal")
    public = FakeS3Client("public")
    factory = FakeClientFactory(internal, public)
    return S3MediaStorage(_settings(), client_factory=factory), internal, public, factory


async def test_clients_are_lazy_and_use_public_vs_internal_endpoints() -> None:
    storage, internal, public, factory = _storage()
    assert factory.calls == []

    url, headers, expires_at = await storage.create_presigned_put_url(
        "trees/t/media/m/foto.png", "image/png", expires_in=60
    )
    assert url.startswith("http://localhost:9000/tree-media/")
    assert headers == {"Content-Type": "image/png"}
    now = datetime.now(UTC)
    assert now + timedelta(seconds=55) <= expires_at <= now + timedelta(seconds=65)
    assert len(factory.calls) == 1
    call = factory.calls[0]
    assert call["service"] == "s3"
    assert call["endpoint_url"] == "http://localhost:9000"
    assert call["aws_access_key_id"] == "key"
    assert call["aws_secret_access_key"] == "secret"
    assert call["region_name"] == "us-east-1"
    assert call["use_ssl"] is False
    config = call["config"]
    assert config.signature_version == "s3v4"
    assert config.s3 == {"addressing_style": "path"}

    presign = public.presign_calls[0]
    assert presign["method"] == "put_object"
    assert presign["Params"] == {
        "Bucket": "tree-media",
        "Key": "trees/t/media/m/foto.png",
        "ContentType": "image/png",
    }
    assert presign["ExpiresIn"] == 60
    assert presign["HttpMethod"] == "PUT"
    assert internal.head_object_calls == []

    assert await storage.head_object("some/key") is True
    assert internal.head_object_calls == [{"Bucket": "tree-media", "Key": "some/key"}]
    assert len(factory.calls) == 2
    assert factory.calls[1]["endpoint_url"] == "http://minio:9000"


async def test_ensure_bucket_creates_missing_bucket_and_caches() -> None:
    storage, internal, _, _ = _storage()
    internal.head_bucket_error = FakeClientError("NoSuchBucket", 404)

    await storage.ensure_bucket()
    await storage.ensure_bucket()

    assert len(internal.head_bucket_calls) == 1
    assert internal.create_bucket_calls == [{"Bucket": "tree-media"}]
    assert storage.bucket == "tree-media"


async def test_ensure_bucket_skips_create_when_present_or_region_config() -> None:
    storage, internal, _, _ = _storage()
    await storage.ensure_bucket()
    assert internal.head_bucket_calls == [{"Bucket": "tree-media"}]
    assert internal.create_bucket_calls == []

    settings = _settings().model_copy(update={"s3_region": "eu-west-1"})
    internal2 = FakeS3Client("internal")
    public2 = FakeS3Client("public")
    internal2.head_bucket_error = FakeClientError("404", 404)
    storage2 = S3MediaStorage(
        settings, client_factory=FakeClientFactory(internal2, public2)
    )
    await storage2.ensure_bucket()
    assert internal2.create_bucket_calls == [
        {
            "Bucket": "tree-media",
            "CreateBucketConfiguration": {"LocationConstraint": "eu-west-1"},
        }
    ]


async def test_ensure_bucket_handles_already_exists_and_errors() -> None:
    storage, internal, _, _ = _storage()
    internal.head_bucket_error = FakeClientError("404", 404)
    internal.create_bucket_error = FakeClientError("BucketAlreadyOwnedByYou", 409)
    await storage.ensure_bucket()

    storage_fail, internal_fail, _, _ = _storage()
    internal_fail.head_bucket_error = RuntimeError("connection refused")
    with pytest.raises(StorageUnavailableError):
        await storage_fail.ensure_bucket()

    storage_create, internal_create, _, _ = _storage()
    internal_create.head_bucket_error = FakeClientError("404", 404)
    internal_create.create_bucket_error = FakeClientError("AccessDenied", 403)
    with pytest.raises(StorageUnavailableError):
        await storage_create.ensure_bucket()


async def test_head_object_missing_and_failures() -> None:
    storage, internal, _, _ = _storage()
    internal.head_object_error = FakeClientError("NoSuchKey", 404)
    assert await storage.head_object("missing") is False

    internal.head_object_error = FakeClientError("404", 404)
    assert await storage.head_object("missing") is False

    internal.head_object_error = FakeClientError("AccessDenied", 403)
    with pytest.raises(StorageUnavailableError):
        await storage.head_object("denied")

    internal.head_object_error = RuntimeError("network down")
    with pytest.raises(StorageUnavailableError):
        await storage.head_object("down")


async def test_get_object_returns_bytes_and_closes_body() -> None:
    storage, internal, _, _ = _storage()
    internal.object_data = b"\x89PNG\r\n"
    assert await storage.get_object("trees/x/foto.png") == b"\x89PNG\r\n"
    assert internal.last_body is not None
    assert internal.last_body.closed is True


async def test_get_object_missing_and_connection_errors() -> None:
    storage, internal, _, _ = _storage()
    internal.get_object_error = FakeClientError("NoSuchKey", 404)
    with pytest.raises(StorageObjectNotFoundError):
        await storage.get_object("missing")

    internal.get_object_error = RuntimeError("connection reset")
    with pytest.raises(StorageUnavailableError):
        await storage.get_object("broken")


async def test_presign_errors_and_invalid_expiry() -> None:
    storage, _, public, _ = _storage()
    with pytest.raises(StorageUnavailableError):
        await storage.create_presigned_put_url("k", "image/png", expires_in=0)

    public.presign_error = RuntimeError("signer down")
    with pytest.raises(StorageUnavailableError):
        await storage.create_presigned_put_url("k", "image/png")


def test_build_media_storage_is_lazy() -> None:
    storage = build_media_storage(_settings())
    assert isinstance(storage, S3MediaStorage)
    assert storage._internal_client is None
    assert storage._public_client is None
