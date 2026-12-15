"""FastAPI application factory."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from tree_app import __version__
from tree_app.application.services.readiness import ReadinessService
from tree_app.infrastructure.config import Settings, get_settings
from tree_app.infrastructure.http.errors import register_exception_handlers
from tree_app.infrastructure.http.middleware import (
    CORRELATION_HEADER,
    CorrelationIdMiddleware,
    SecurityHeadersMiddleware,
)
from tree_app.infrastructure.http.routes.health import router as health_router
from tree_app.infrastructure.logging import configure_logging
from tree_app.infrastructure.readiness import build_readiness_service


def _normalize_prefix(prefix: str) -> str:
    cleaned = prefix.strip()
    if not cleaned or cleaned == "/":
        return ""
    if not cleaned.startswith("/"):
        cleaned = "/" + cleaned
    return cleaned.rstrip("/")


def create_app(
    settings: Settings | None = None,
    readiness_service: ReadinessService | None = None,
) -> FastAPI:
    """Create and wire the Tree FastAPI application without connecting to dependencies."""
    resolved_settings = settings if settings is not None else get_settings()
    configure_logging(resolved_settings)

    app = FastAPI(
        title="Tree API",
        version=__version__,
        description="API de la plataforma genealógica Tree",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )
    app.state.settings = resolved_settings
    app.state.readiness_service = (
        readiness_service
        if readiness_service is not None
        else build_readiness_service(resolved_settings)
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved_settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[CORRELATION_HEADER],
    )
    if resolved_settings.security_headers:
        app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(CorrelationIdMiddleware)

    register_exception_handlers(app)
    app.include_router(health_router, prefix=_normalize_prefix(resolved_settings.api_prefix))
    return app
