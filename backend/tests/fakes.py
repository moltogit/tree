"""Test fakes for readiness checkers and HTTP helpers."""

import httpx
from fastapi import FastAPI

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
