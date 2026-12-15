"""HTTP response schemas aligned with contracts/openapi.yaml."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from tree_app import SERVICE_NAME, __version__
from tree_app.domain.value_objects.readiness import CheckState, ReadinessState


class HealthResponse(BaseModel):
    """HealthResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"
    service: str = SERVICE_NAME
    version: str = __version__


class ReadyResponse(BaseModel):
    """ReadyResponse contract schema."""

    model_config = ConfigDict(extra="forbid")

    status: ReadinessState
    checks: dict[str, CheckState]


class ProblemDetails(BaseModel):
    """RFC 7807/9457 problem details."""

    type: str
    title: str
    status: int = Field(ge=400, le=599)
    detail: str | None = None
    instance: str | None = None
    errors: list[dict[str, Any]] | None = None
