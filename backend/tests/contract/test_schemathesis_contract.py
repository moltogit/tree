"""Property-based contract tests using the frozen OpenAPI document and Schemathesis.

Schemathesis 4.x is used through its Python API:

1. ``schemathesis.openapi.from_dict`` loads ``contracts/openapi.yaml``.
2. The in-process FastAPI app is bound as ``schema.app`` so requests run over
   Schemathesis' ASGI transport (no network, no external server).
3. Hypothesis draws positive cases from each operation's generated strategy
   with ``derandomize=True`` for deterministic runs.
4. ``case.call_and_validate()`` sends the generated request and validates the
   response status, media type and JSON schema against the frozen contract.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import schemathesis
import yaml
from fastapi import FastAPI
from hypothesis import HealthCheck, given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st
from schemathesis import GenerationMode
from schemathesis.specs.openapi.checks import response_schema_conformance


def _contract_path() -> Path:
    return Path(__file__).resolve().parents[3] / "contracts" / "openapi.yaml"


def _operation_ids() -> list[str]:
    loaded = yaml.safe_load(_contract_path().read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    operation_ids: list[str] = []
    for path_item in loaded["paths"].values():
        for method, operation in path_item.items():
            if method.startswith("x-") or method in {"parameters", "servers"}:
                continue
            operation_ids.append(str(operation["operationId"]))
    return operation_ids


OPERATION_IDS = _operation_ids()


def _find_operation(schema: Any, operation_id: str) -> Any:
    for result in schema.get_all_operations():
        operation = result.ok()
        if operation is None:
            continue
        if operation.definition.raw.get("operationId") == operation_id:
            return operation
    raise AssertionError(f"Operation {operation_id} not found in contract")


def _quick_create_case_is_semantically_valid(case: Any) -> bool:
    """Filter contract-positive draws the frozen schema cannot express.

    ``QuickCreatePersonRequest`` requires ``relation_kind`` whenever
    ``relative_to_person_id`` is present, but OpenAPI has no cross-field
    conditional for it. The backend validation stays strict; the generator only
    skips those semantically impossible draws.
    """
    body = getattr(case, "body", None)
    if not isinstance(body, dict):
        return True
    return not (
        body.get("relative_to_person_id") is not None
        and body.get("relation_kind") is None
    )


@pytest.mark.parametrize("operation_id", OPERATION_IDS)
@hypothesis_settings(
    max_examples=3,
    deadline=None,
    database=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(data=st.data())
def test_schemathesis_positive_cases_match_contract(
    operation_id: str,
    data: st.DataObject,
    app: FastAPI,
    contract_doc: dict[str, Any],
) -> None:
    implemented_ids = {
        operation.get("operationId")
        for path_item in app.openapi()["paths"].values()
        for method, operation in path_item.items()
        if method not in {"parameters", "servers"}
    }
    if operation_id not in implemented_ids:
        pytest.skip(f"Operation {operation_id} not implemented yet in this milestone")
    schema = schemathesis.openapi.from_dict(contract_doc)
    schema.app = app
    operation = _find_operation(schema, operation_id)
    strategy = operation.as_strategy(generation_mode=GenerationMode.POSITIVE)
    if operation_id == "quickCreatePerson":
        strategy = strategy.filter(_quick_create_case_is_semantically_valid)
    case = data.draw(strategy, label=f"{operation_id} positive case")
    if operation_id == "queryAi":
        # The frozen contract declares the SSE body as a bare string, while
        # Schemathesis 4.x validates each parsed SSE event object against the
        # response schema. Skip only that incompatible schema check and assert
        # the SSE protocol explicitly; status/content-type still validate.
        response = case.call_and_validate(
            excluded_checks=[response_schema_conformance]
        )
        assert response.status_code == 200
        content_type = response.headers["content-type"]
        if isinstance(content_type, list):
            content_type = content_type[0] if content_type else ""
        assert content_type.startswith("text/event-stream")
        assert "event: token" in response.text
        assert "event: done" in response.text
    else:
        response = case.call_and_validate()
    assert response.status_code < 500
    assert case.operation.app is app


def test_schemathesis_contract_operation_inventory(app: FastAPI) -> None:
    loaded = yaml.safe_load(_contract_path().read_text(encoding="utf-8"))
    schema = schemathesis.openapi.from_dict(loaded)
    operation_ids = {
        operation.definition.raw["operationId"]
        for result in schema.get_all_operations()
        if (operation := result.ok()) is not None
    }
    implemented_ids = {
        operation.get("operationId")
        for path_item in app.openapi()["paths"].values()
        for method, operation in path_item.items()
        if method not in {"parameters", "servers"}
    }
    assert operation_ids == set(OPERATION_IDS)
    assert implemented_ids <= set(OPERATION_IDS)
    assert len(operation_ids) == len(OPERATION_IDS)
