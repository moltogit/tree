"""Async HTTP helpers for contract tests."""

from typing import Any

import httpx
from fastapi import FastAPI


async def request(
    app: FastAPI, method: str, path: str, **kwargs: Any
) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        return await client.request(method, path, **kwargs)


async def get(app: FastAPI, path: str, **kwargs: Any) -> httpx.Response:
    return await request(app, "GET", path, **kwargs)


async def post(app: FastAPI, path: str, **kwargs: Any) -> httpx.Response:
    return await request(app, "POST", path, **kwargs)


async def patch(app: FastAPI, path: str, **kwargs: Any) -> httpx.Response:
    return await request(app, "PATCH", path, **kwargs)


async def delete(app: FastAPI, path: str, **kwargs: Any) -> httpx.Response:
    return await request(app, "DELETE", path, **kwargs)
