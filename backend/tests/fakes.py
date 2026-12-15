"""Test fakes for readiness checkers, storage and HTTP helpers."""

from datetime import UTC, datetime, timedelta
from urllib.parse import quote

import httpx
from fastapi import FastAPI

from tree_app.application.ports.storage import (
    StorageObjectNotFoundError,
    StorageUnavailableError,
)
from tree_app.domain.value_objects.readiness import CheckState


class FakeChecker:
    """Configurable readiness checker that can return a state or raise."""

    def __init__(self, name: str, state: CheckState | Exception = CheckState.OK) -> None:
        self.name = name
        self.state = state
        self.calls = 0

    async def check(self) -> CheckState:
        self.calls += 1
        if isinstance(self.state, Exception):
            raise self.state
        return self.state


async def get(app: FastAPI, path: str, **kwargs: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.get(path, **kwargs)  # type: ignore[arg-type]


async def post(app: FastAPI, path: str, **kwargs: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.post(path, **kwargs)  # type: ignore[arg-type]


class FakeMediaStorage:
    """In-memory MediaStoragePort fake for unit/integration tests."""

    def __init__(
        self,
        *,
        endpoint: str = "http://localhost:9000",
        bucket: str = "tree-media",
        fail_ensure: bool = False,
        fail_presign: bool = False,
        fail_head: bool = False,
        fail_get: bool = False,
    ) -> None:
        self.endpoint = endpoint
        self.bucket = bucket
        self.fail_ensure = fail_ensure
        self.fail_presign = fail_presign
        self.fail_head = fail_head
        self.fail_get = fail_get
        self.objects: dict[str, bytes] = {}
        self.bucket_ensured = False
        self.ensure_calls = 0
        self.calls: list[tuple[str, dict[str, object]]] = []

    async def ensure_bucket(self) -> None:
        self.calls.append(("ensure_bucket", {}))
        if self.fail_ensure:
            raise StorageUnavailableError("fake storage unavailable")
        self.ensure_calls += 1
        self.bucket_ensured = True

    async def create_presigned_put_url(
        self,
        key: str,
        content_type: str,
        expires_in: int = 900,
    ) -> tuple[str, dict[str, str], datetime]:
        self.calls.append(
            (
                "create_presigned_put_url",
                {
                    "key": key,
                    "content_type": content_type,
                    "expires_in": expires_in,
                },
            )
        )
        if self.fail_presign:
            raise StorageUnavailableError("fake presign unavailable")
        now = datetime.now(UTC)
        url = (
            f"{self.endpoint}/{self.bucket}/{quote(key, safe='/')}"
            f"?X-Amz-Expires={expires_in}&X-Amz-Signature=fake"
        )
        return url, {"Content-Type": content_type}, now + timedelta(seconds=expires_in)

    async def head_object(self, key: str) -> bool:
        self.calls.append(("head_object", {"key": key}))
        if self.fail_head:
            raise StorageUnavailableError("fake head unavailable")
        return key in self.objects

    async def get_object(self, key: str) -> bytes:
        self.calls.append(("get_object", {"key": key}))
        if self.fail_get:
            raise StorageUnavailableError("fake get unavailable")
        if key not in self.objects:
            raise StorageObjectNotFoundError("missing object")
        return self.objects[key]

    def put_object(self, key: str, data: bytes) -> None:
        self.objects[key] = data
