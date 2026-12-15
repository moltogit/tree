"""Contract smoke tests: verify HTTP responses against contracts/openapi.yaml schemas."""

from pathlib import Path
from typing import Any

import yaml

from tests.fakes import FakeChecker, get
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain.value_objects.readiness import CheckState
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http import create_app


def _load_contract() -> dict[str, Any]:
    contract_path = Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml"
    data = yaml.safe_load(contract_path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _app() -> Any:
    return create_app(
        settings=Settings(_env_file=None),
        readiness_service=ReadinessService(
            [
                FakeChecker("database", CheckState.OK),
                FakeChecker("redis", CheckState.SKIPPED),
            ]
        ),
    )


def _assert_health_schema(payload: dict[str, Any], schema: dict[str, Any]) -> None:
    assert set(payload) == set(schema["properties"])
    assert set(schema["required"]) <= set(payload)
    assert payload["status"] == schema["properties"]["status"]["const"]
    assert isinstance(payload["service"], str)
    assert isinstance(payload["version"], str)


async def test_health_matches_contract_schema() -> None:
    contract = _load_contract()
    schema = contract["components"]["schemas"]["HealthResponse"]

    response = await get(_app(), "/api/v1/health")

    assert response.status_code == 200
    _assert_health_schema(response.json(), schema)


async def test_ready_matches_contract_schema() -> None:
    contract = _load_contract()
    schema = contract["components"]["schemas"]["ReadyResponse"]

    response = await get(_app(), "/api/v1/ready")

    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == set(schema["properties"])
    assert payload["status"] in schema["properties"]["status"]["enum"]
    check_enum = schema["properties"]["checks"]["additionalProperties"]["enum"]
    for state in payload["checks"].values():
        assert state in check_enum


async def test_problem_details_matches_contract_schema() -> None:
    contract = _load_contract()
    schema = contract["components"]["schemas"]["ProblemDetails"]

    response = await get(_app(), "/api/v1/missing")

    assert response.status_code == 404
    payload = response.json()
    for required_field in schema["required"]:
        assert required_field in payload
    assert isinstance(payload["type"], str)
    assert isinstance(payload["title"], str)
    assert schema["properties"]["status"]["minimum"] <= payload["status"] <= 599
