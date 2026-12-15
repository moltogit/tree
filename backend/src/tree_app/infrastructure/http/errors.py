"""RFC 7807/9457 problem details error handling."""

from http import HTTPStatus
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse, Response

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
        errors: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail or title)
        self.status = status
        self.title = title
        self.detail = detail
        self.problem_type = problem_type
        self.instance = instance
        self.errors = errors
        self.headers = headers


def problem_response(
    *,
    status_code: int,
    title: str,
    detail: str | None = None,
    instance: str | None = None,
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
        instance=instance,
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
        errors=exc.errors,
        problem_type=exc.problem_type,
        headers=exc.headers,
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> Response:
    logger.exception("unhandled_exception", path=request.url.path)
    return problem_response(
        status_code=500,
        title="Internal Server Error",
        detail="An unexpected error occurred",
        instance=request.url.path,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register all RFC 7807/9457 handlers on the FastAPI app."""
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(ApiProblem, api_problem_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
