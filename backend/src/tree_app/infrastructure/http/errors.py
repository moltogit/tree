"""RFC 7807/9457 problem details error handling."""

from __future__ import annotations

from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse, Response

from tree_app.application.ports.external_genealogy import ExternalProviderError
from tree_app.application.ports.llm import ProviderError
from tree_app.application.ports.storage import StorageUnavailableError
from tree_app.domain.errors import (
    AncestryCycleError,
    ChronologicalInconsistencyError,
    ConflictError,
    DomainError,
    ForbiddenError,
    NotFoundError,
    SelfRelationshipError,
    ShareExpiredError,
    ShareRevokedError,
    TreeMismatchError,
    ValidationError,
)
from tree_app.infrastructure.http.schemas import ProblemDetails

PROBLEM_CONTENT_TYPE = "application/problem+json"
DEFAULT_PROBLEM_TYPE = "about:blank"

logger = structlog.get_logger(__name__)


class ApiProblem(Exception):
    """Domain/application-agnostic HTTP problem raised by adapters."""

    def __init__(
        self,
        *,
        status: int,
        title: str,
        detail: str | None = None,
        problem_type: str = DEFAULT_PROBLEM_TYPE,
        instance: str | None = None,
        code: str | None = None,
        errors: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail or title)
        self.status = status
        self.title = title
        self.detail = detail
        self.problem_type = problem_type
        self.instance = instance
        self.code = code
        self.errors = errors
        self.headers = headers


def _sanitize_instance(instance: str | None) -> str | None:
    if instance is None:
        return None
    return quote(instance, safe="/:@!$&'()*+,;=-._~")


def problem_response(
    *,
    status_code: int,
    title: str,
    detail: str | None = None,
    instance: str | None = None,
    code: str | None = None,
    errors: list[dict[str, Any]] | None = None,
    problem_type: str = DEFAULT_PROBLEM_TYPE,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build a ProblemDetails JSON response with the proper media type."""
    problem = ProblemDetails(
        type=problem_type,
        title=title,
        status=status_code,
        detail=detail,
        instance=_sanitize_instance(instance),
        code=code,
        errors=errors,
    )
    return JSONResponse(
        status_code=status_code,
        content=problem.model_dump(mode="json", exclude_none=True),
        media_type=PROBLEM_CONTENT_TYPE,
        headers=headers,
    )


def _status_title(status_code: int) -> str:
    try:
        return HTTPStatus(status_code).phrase
    except ValueError:
        return "Error"


async def http_exception_handler(request: Request, exc: Exception) -> Response:
    if not isinstance(exc, StarletteHTTPException):
        return await unhandled_exception_handler(request, exc)
    detail = exc.detail if isinstance(exc.detail, str) else None
    headers = dict(exc.headers) if exc.headers is not None else None
    return problem_response(
        status_code=exc.status_code,
        title=_status_title(exc.status_code),
        detail=detail,
        instance=request.url.path,
        headers=headers,
    )


async def validation_exception_handler(request: Request, exc: Exception) -> Response:
    if not isinstance(exc, RequestValidationError):
        return await unhandled_exception_handler(request, exc)
    errors: list[dict[str, Any]] = []
    for error in exc.errors():
        location = error.get("loc", ())
        loc_list = [location] if isinstance(location, str) else [str(part) for part in location]
        errors.append(
            {
                "location": loc_list,
                "message": str(error.get("msg", "")),
                "type": str(error.get("type", "")),
            }
        )
    return problem_response(
        status_code=422,
        title="Unprocessable Entity",
        detail="Request validation failed",
        instance=request.url.path,
        errors=errors,
    )


async def api_problem_handler(request: Request, exc: Exception) -> Response:
    if not isinstance(exc, ApiProblem):
        return await unhandled_exception_handler(request, exc)
    return problem_response(
        status_code=exc.status,
        title=exc.title,
        detail=exc.detail,
        instance=exc.instance or request.url.path,
        code=exc.code,
        errors=exc.errors,
        problem_type=exc.problem_type,
        headers=exc.headers,
    )


def _domain_problem(exc: DomainError) -> tuple[int, str, str]:
    if isinstance(exc, NotFoundError):
        return 404, "Not Found", exc.code
    if isinstance(exc, ForbiddenError):
        return 403, "Forbidden", exc.code
    if isinstance(exc, ShareExpiredError):
        return 410, "Gone", exc.code
    if isinstance(exc, ShareRevokedError):
        return 410, "Gone", exc.code
    if isinstance(exc, AncestryCycleError):
        return 409, "Conflict", "ancestry_cycle"
    if isinstance(exc, SelfRelationshipError):
        return 422, "Unprocessable Entity", exc.code
    if isinstance(exc, ChronologicalInconsistencyError):
        return 422, "Unprocessable Entity", exc.code
    if isinstance(exc, ConflictError):
        return 409, "Conflict", exc.code
    if isinstance(exc, TreeMismatchError):
        return 409, "Conflict", exc.code
    if isinstance(exc, ValidationError):
        return 422, "Unprocessable Entity", exc.code
    return 422, "Unprocessable Entity", exc.code


async def domain_exception_handler(request: Request, exc: Exception) -> Response:
    if not isinstance(exc, DomainError):
        return await unhandled_exception_handler(request, exc)
    status_code, title, code = _domain_problem(exc)
    return problem_response(
        status_code=status_code,
        title=title,
        detail=exc.message,
        instance=request.url.path,
        code=code,
    )


async def storage_unavailable_handler(request: Request, exc: Exception) -> Response:
    if not isinstance(exc, StorageUnavailableError):
        return await unhandled_exception_handler(request, exc)
    return problem_response(
        status_code=503,
        title="Service Unavailable",
        detail=str(exc) or "Object storage is unavailable",
        instance=request.url.path,
        code="storage_unavailable",
    )


async def provider_error_handler(request: Request, exc: Exception) -> Response:
    if not isinstance(exc, ProviderError):
        return await unhandled_exception_handler(request, exc)
    status_code = exc.status if 400 <= exc.status <= 599 else 503
    return problem_response(
        status_code=status_code,
        title=_status_title(status_code),
        detail=exc.message,
        instance=request.url.path,
        code=exc.code,
    )


async def external_provider_error_handler(
    request: Request, exc: Exception
) -> Response:
    if not isinstance(exc, ExternalProviderError):
        return await unhandled_exception_handler(request, exc)
    status_code = exc.status if 400 <= exc.status <= 599 else 503
    return problem_response(
        status_code=status_code,
        title=_status_title(status_code),
        detail=exc.message,
        instance=request.url.path,
        code=exc.code,
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> Response:
    logger.exception("unhandled_exception", path=request.url.path)
    return problem_response(
        status_code=500,
        title="Internal Server Error",
        detail="An unexpected error occurred",
        instance=request.url.path,
    )


_DOMAIN_ERROR_TYPES: tuple[type[Exception], ...] = (
    DomainError,
    NotFoundError,
    ValidationError,
    AncestryCycleError,
    SelfRelationshipError,
    ChronologicalInconsistencyError,
    ConflictError,
    TreeMismatchError,
    ForbiddenError,
    ShareExpiredError,
    ShareRevokedError,
)


def register_exception_handlers(app: FastAPI) -> None:
    """Register all RFC 7807/9457 handlers on the FastAPI app."""
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(ApiProblem, api_problem_handler)
    app.add_exception_handler(StorageUnavailableError, storage_unavailable_handler)
    app.add_exception_handler(ProviderError, provider_error_handler)
    app.add_exception_handler(
        ExternalProviderError, external_provider_error_handler
    )
    for error_type in _DOMAIN_ERROR_TYPES:
        app.add_exception_handler(error_type, domain_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
