"""Tests for API security headers and their interaction with CORS."""

from __future__ import annotations

import httpx

from tests.fakes import get
from tree_app.application.services.readiness import ReadinessService
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http import create_app
from tree_app.infrastructure.http.middleware import (
    CONTENT_SECURITY_POLICY,
    CROSS_ORIGIN_RESOURCE_POLICY,
    PERMISSIONS_POLICY,
    STRICT_TRANSPORT_SECURITY,
)


def _app(**overrides: object) -> object:
    return create_app(
        settings=Settings(
            _env_file=None,
            database_url="",
            redis_url="",
            rate_limit_per_minute=0,
            **overrides,  # type: ignore[arg-type]
        ),
        readiness_service=ReadinessService([]),
    )


async def test_security_headers_include_csp_hsts_permissions_and_corp() -> None:
    response = await get(_app(), "/api/v1/health")

    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert (
        response.headers["Referrer-Policy"]
        == "strict-origin-when-cross-origin"
    )
    csp = response.headers["Content-Security-Policy"]
    assert csp == CONTENT_SECURITY_POLICY
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp
    assert "style-src 'self' 'unsafe-inline'" in csp
    assert "img-src 'self' data: blob: http://localhost:* http://127.0.0.1:*" in csp
    assert "connect-src 'self' http://localhost:* http://127.0.0.1:*" in csp
    assert "font-src 'self'" in csp
    assert "object-src 'none'" in csp
    assert "base-uri 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert (
        response.headers["Strict-Transport-Security"]
        == STRICT_TRANSPORT_SECURITY
    )
    assert (
        response.headers["Strict-Transport-Security"]
        == "max-age=31536000; includeSubDomains"
    )
    assert response.headers["Permissions-Policy"] == PERMISSIONS_POLICY
    assert (
        response.headers["Permissions-Policy"]
        == "camera=(), microphone=(), geolocation=()"
    )
    assert (
        response.headers["Cross-Origin-Resource-Policy"]
        == CROSS_ORIGIN_RESOURCE_POLICY
    )
    assert (
        response.headers["Cross-Origin-Resource-Policy"] == "same-site"
    )


async def test_security_headers_disabled_removes_all_headers() -> None:
    response = await get(
        _app(security_headers=False), "/api/v1/health"
    )

    assert response.status_code == 200
    for header in (
        "X-Content-Type-Options",
        "X-Frame-Options",
        "Referrer-Policy",
        "Content-Security-Policy",
        "Strict-Transport-Security",
        "Permissions-Policy",
        "Cross-Origin-Resource-Policy",
    ):
        assert header not in response.headers


async def test_cors_preflight_still_works_with_security_headers() -> None:
    app = _app()
    transport = httpx.ASGITransport(app=app)  # type: ignore[arg-type]
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        response = await client.options(
            "/api/v1/trees",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )

    assert response.status_code == 200
    assert (
        response.headers["access-control-allow-origin"]
        == "http://localhost:5173"
    )
    assert response.headers["Content-Security-Policy"] == CONTENT_SECURITY_POLICY
    assert (
        response.headers["Strict-Transport-Security"]
        == STRICT_TRANSPORT_SECURITY
    )
    assert response.headers["X-Correlation-ID"]


async def test_error_responses_include_security_headers() -> None:
    missing = await get(_app(), "/api/v1/does-not-exist")
    assert missing.status_code == 404
    assert missing.headers["Content-Security-Policy"] == CONTENT_SECURITY_POLICY
    assert missing.headers["X-Frame-Options"] == "DENY"
