"""Health and readiness endpoints."""

from fastapi import APIRouter, Request

from tree_app import SERVICE_NAME, __version__
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain.value_objects.readiness import CheckState, ReadinessState
from tree_app.infrastructure.http.errors import ApiProblem
from tree_app.infrastructure.http.schemas import HealthResponse, ProblemDetails, ReadyResponse

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Liveness probe",
    operation_id="getHealth",
)
async def get_health() -> HealthResponse:
    return HealthResponse(status="ok", service=SERVICE_NAME, version=__version__)


@router.get(
    "/ready",
    response_model=ReadyResponse,
    summary="Readiness probe",
    operation_id="getReady",
    responses={
        503: {
            "model": ProblemDetails,
            "description": "Servicio no listo",
        }
    },
)
async def get_ready(request: Request) -> ReadyResponse:
    readiness: ReadinessService = request.app.state.readiness_service
    report = await readiness.check()
    if report.status is ReadinessState.DEGRADED:
        failed = [
            name for name, state in report.checks.items() if state is CheckState.ERROR
        ]
        failed_detail = ", ".join(failed) if failed else "unknown"
        raise ApiProblem(
            status=503,
            title="Service Unavailable",
            detail=f"Service not ready: {failed_detail}",
            problem_type="about:blank",
        )
    return ReadyResponse(status=report.status, checks=report.checks)
