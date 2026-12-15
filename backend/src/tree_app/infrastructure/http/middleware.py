"""HTTP middleware: correlation IDs, request logging and security headers."""

import time
import uuid

import structlog
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from tree_app.infrastructure.http.errors import unhandled_exception_handler

CORRELATION_HEADER = "X-Correlation-ID"
TREE_HEADER = "X-Tree-ID"

logger = structlog.get_logger(__name__)


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Assign/propagate X-Correlation-ID and bind logging context."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        correlation_id = request.headers.get(CORRELATION_HEADER) or uuid.uuid4().hex
        tree_id = request.headers.get(TREE_HEADER)

        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(correlation_id=correlation_id)
        if tree_id:
            structlog.contextvars.bind_contextvars(tree_id=tree_id)
        request.state.correlation_id = correlation_id

        started_at = time.perf_counter()
        logger.info("http_request_started", method=request.method, path=request.url.path)
        try:
            response = await call_next(request)
        except Exception as exc:
            logger.info("http_request_failed", method=request.method, path=request.url.path)
            response = await unhandled_exception_handler(request, exc)

        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        response.headers[CORRELATION_HEADER] = correlation_id
        logger.info(
            "http_request_completed",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=duration_ms,
        )
        structlog.contextvars.clear_contextvars()
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Adds basic hardening headers to every response."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response
