"""HTTP contract tests for all v1 endpoints, validation and error mapping."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI

from tests.contract.conftest import FakeTreeService, StaticChecker
from tests.contract.http_helpers import delete, get, patch, post
from tree_app.application.dto import LinkView
from tree_app.application.services.graph_service import TreeService
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain import (
    AncestryCycleError,
    ChronologicalInconsistencyError,
    ConflictError,
    DomainError,
    FuzzyDate,
    Gender,
    NotFoundError,
    Person,
    Point,
    SelfRelationshipError,
    Tree,
    TreeMismatchError,
    Union,
    ValidationError,
)
from tree_app.domain.value_objects.readiness import CheckState
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http import create_app
from tree_app.infrastructure.http import errors as http_errors
from tree_app.infrastructure.http.schemas import ProblemDetails, UpdatePersonRequest

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def _assert_problem(
    response: Any,
    *,
    status: int,
    title: str,
    code: str,
    detail: str | None = None,
) -> dict[str, Any]:
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["type"] == "about:blank"
    assert body["title"] == title
    assert body["status"] == status
    assert body["code"] == code
    if detail is not None:
        assert body["detail"] == detail
    return body


async def test_health_and_ready_contract(app: FastAPI) -> None:
    health = await get(app, "/api/v1/health")
    assert health.status_code == 200
    assert health.headers["content-type"].startswith("application/json")
    assert health.json() == {
        "status": "ok",
        "service": "tree-api",
        "version": "0.0.1",
    }

    ready = await get(app, "/api/v1/ready")
    assert ready.status_code == 200
    assert ready.headers["content-type"].startswith("application/json")
    assert ready.json() == {"status": "ready", "checks": {"database": "ok"}}


async def test_ready_degraded_problem_has_no_code_when_none(app: FastAPI) -> None:
    degraded_app = create_app(
        settings=Settings(_env_file=None),
        readiness_service=ReadinessService(
            [StaticChecker("database", CheckState.ERROR)]
        ),
        tree_service=FakeTreeService(),
    )
    response = await get(degraded_app, "/api/v1/ready")
    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["title"] == "Service Unavailable"
    assert "code" not in body


async def test_openapi_paths_methods_and_operation_ids_match_contract(
    app: FastAPI, contract_doc: dict[str, Any]
) -> None:
    generated = app.openapi()
    prefix = "/api/v1"

    expected_ops: dict[tuple[str, str], str] = {}
    for path, item in contract_doc["paths"].items():
        for method, operation in item.items():
            if method.startswith("x-") or method in {"parameters", "servers"}:
                continue
            expected_ops[(path, method.lower())] = operation["operationId"]

    actual_ops: dict[tuple[str, str], str] = {}
    for path, item in generated["paths"].items():
        stripped = path.removeprefix(prefix)
        for method, operation in item.items():
            if method in {"parameters", "servers"}:
                continue
            actual_ops[(stripped, method.lower())] = operation["operationId"]

    assert actual_ops == expected_ops
    assert len(actual_ops) == len(expected_ops)
    # Contract has no auth requirement.
    assert "securitySchemes" not in generated.get("components", {})
    assert generated.get("security") is None


async def test_create_tree_without_body_and_with_defaults(
    app: FastAPI, fake_service: FakeTreeService
) -> None:
    response = await post(app, "/api/v1/trees")
    assert response.status_code == 201
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert set(body) == {"tree", "root_person"}
    assert body["tree"]["name"] == "Mi árbol"
    assert body["root_person"] is not None
    assert body["root_person"]["display_name"] == "Sin nombre"
    assert body["root_person"]["is_living"] is True
    assert body["root_person"]["gender"] == "unknown"
    assert body["root_person"]["birth_date"] is None
    assert "undo_token" not in body
    method, kwargs = fake_service.calls[-1]
    assert method == "create_tree"
    assert kwargs == {"name": "Mi árbol", "create_root_person": True}


async def test_create_tree_empty_json_and_explicit_values(app: FastAPI) -> None:
    response = await post(app, "/api/v1/trees", json={})
    assert response.status_code == 201
    assert response.json()["tree"]["name"] == "Mi árbol"

    explicit = await post(
        app,
        "/api/v1/trees",
        json={"name": "Familia", "create_root_person": False},
    )
    assert explicit.status_code == 201
    assert explicit.json()["root_person"] is None
    assert explicit.json()["tree"]["name"] == "Familia"


async def test_create_tree_rejects_unknown_field(app: FastAPI) -> None:
    response = await post(app, "/api/v1/trees", json={"unexpected": 1})
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["title"] == "Unprocessable Entity"
    assert isinstance(body["errors"], list)


async def test_list_trees_get_update_and_living_flag(
    app: FastAPI, fake_service: FakeTreeService
) -> None:
    created = await post(app, "/api/v1/trees", json={"name": "Inicial"})
    tree_id = created.json()["tree"]["id"]
    root_id = created.json()["root_person"]["id"]
    # Set birth date far in the past so the living estimate is false.
    await fake_service.update_person(
        UUID(root_id),
        {"birth_date": FuzzyDate.parse("1900")},
    )

    listed = await get(app, "/api/v1/trees")
    assert listed.status_code == 200
    assert [t["id"] for t in listed.json()["trees"]] == [tree_id]

    fetched = await get(app, f"/api/v1/trees/{tree_id}")
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Inicial"

    renamed = await patch(
        app, f"/api/v1/trees/{tree_id}", json={"name": "Renombrado"}
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Renombrado"

    person = await get(app, f"/api/v1/persons/{root_id}")
    assert person.status_code == 200
    payload = person.json()
    assert payload["is_living"] is False
    assert payload["birth_date"] == {
        "raw": "1900",
        "qualifier": "exact",
        "precision": "year",
        "year": 1900,
        "month": None,
        "day": None,
        "end_year": None,
        "end_month": None,
        "end_day": None,
    }
    assert payload["position"] is None
    assert payload["tree_id"] == tree_id


async def test_update_tree_validation(app: FastAPI) -> None:
    created = await post(app, "/api/v1/trees", json={})
    tree_id = created.json()["tree"]["id"]
    missing_name = await patch(app, f"/api/v1/trees/{tree_id}", json={})
    assert missing_name.status_code == 422
    extra = await patch(
        app, f"/api/v1/trees/{tree_id}", json={"name": "x", "extra": True}
    )
    assert extra.status_code == 422
    whitespace = await patch(app, f"/api/v1/trees/{tree_id}", json={"name": "   "})
    assert whitespace.status_code == 422
    assert whitespace.json()["code"] == "validation_error"
    assert whitespace.headers["content-type"].startswith("application/problem+json")


async def test_subgraph_endpoint_and_query_validation(
    app: FastAPI, fake_service: FakeTreeService
) -> None:
    created = await post(app, "/api/v1/trees", json={})
    tree_id = created.json()["tree"]["id"]
    root_id = created.json()["root_person"]["id"]
    quick = await post(
        app,
        f"/api/v1/trees/{tree_id}/persons/quick",
        json={
            "display_name": "Hija",
            "position": {"x": 1.5, "y": -2.5},
            "relative_to_person_id": root_id,
            "relation_kind": "child",
        },
    )
    assert quick.status_code == 201

    response = await get(
        app,
        f"/api/v1/trees/{tree_id}/subgraph",
        params={"root_person_id": root_id, "depth": 3},
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"tree", "persons", "unions", "links"}
    assert len(body["persons"]) == 2
    assert len(body["unions"]) == 1
    assert len(body["links"]) == 1
    assert body["links"][0]["kind"] == "parent_child"
    _, kwargs = fake_service.calls[-1]
    assert kwargs == {
        "tree_id": UUID(tree_id),
        "root_person_id": UUID(root_id),
        "depth": 3,
    }

    depth_too_small = await get(
        app, f"/api/v1/trees/{tree_id}/subgraph", params={"depth": 0}
    )
    assert depth_too_small.status_code == 422
    depth_too_big = await get(
        app, f"/api/v1/trees/{tree_id}/subgraph", params={"depth": 13}
    )
    assert depth_too_big.status_code == 422
    bad_root = await get(
        app, f"/api/v1/trees/{tree_id}/subgraph", params={"root_person_id": "bad"}
    )
    assert bad_root.status_code == 422
    bad_tree = await get(app, "/api/v1/trees/not-a-uuid/subgraph")
    assert bad_tree.status_code == 422


async def test_person_get_and_delete(app: FastAPI, fake_service: FakeTreeService) -> None:
    created = await post(app, "/api/v1/trees", json={})
    root_id = UUID(created.json()["root_person"]["id"])

    fetched = await get(app, f"/api/v1/persons/{root_id}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == str(root_id)

    deleted = await delete(app, f"/api/v1/persons/{root_id}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted_person_id"] == str(root_id)
    assert isinstance(deleted.json()["undo_token"], str)

    bad_id = await get(app, "/api/v1/persons/not-a-uuid")
    assert bad_id.status_code == 422
    missing_delete_field = await delete(app, f"/api/v1/persons/{uuid4()}")
    assert missing_delete_field.status_code == 200


async def test_patch_person_partial_semantics_and_serialization(
    app: FastAPI, fake_service: FakeTreeService
) -> None:
    created = await post(app, "/api/v1/trees", json={})
    person_id = UUID(created.json()["root_person"]["id"])

    only_name = await patch(
        app, f"/api/v1/persons/{person_id}", json={"display_name": "Ana"}
    )
    assert only_name.status_code == 200
    method, kwargs = fake_service.calls[-1]
    assert method == "update_person"
    assert set(kwargs["changes"]) == {"display_name"}
    assert kwargs["changes"]["display_name"] == "Ana"
    body = only_name.json()
    assert set(body) == {"person", "undo_token"}
    assert body["person"]["display_name"] == "Ana"
    assert body["person"]["gender"] == "unknown"

    full = await patch(
        app,
        f"/api/v1/persons/{person_id}",
        json={
            "gender": "female",
            "birth_date": {"raw": "BET 1940 AND 1945"},
            "death_date": {"raw": "ABT 2000"},
            "birth_place": "Rosario",
            "death_place": "Santa Fe",
            "notes": "N",
            "position": {"x": 4, "y": 8.5},
        },
    )
    assert full.status_code == 200
    _, kwargs = fake_service.calls[-1]
    changes = kwargs["changes"]
    assert set(changes) == {
        "gender",
        "birth_date",
        "death_date",
        "birth_place",
        "death_place",
        "notes",
        "position",
    }
    assert changes["gender"] is Gender.FEMALE
    assert changes["birth_date"] == FuzzyDate.parse("BET 1940 AND 1945")
    assert changes["death_date"] == FuzzyDate.parse("ABT 2000")
    assert changes["position"] == Point(4.0, 8.5)
    body = full.json()
    assert body["person"]["gender"] == "female"
    assert body["person"]["birth_date"]["qualifier"] == "between"
    assert body["person"]["birth_date"]["precision"] == "year"
    assert body["person"]["birth_date"]["end_year"] == 1945
    assert body["person"]["death_date"]["qualifier"] == "about"
    assert body["person"]["position"] == {"x": 4.0, "y": 8.5}
    assert body["person"]["is_living"] is False

    cleared = await patch(
        app,
        f"/api/v1/persons/{person_id}",
        json={
            "birth_date": None,
            "death_date": None,
            "birth_place": None,
            "death_place": None,
            "notes": None,
            "position": None,
        },
    )
    assert cleared.status_code == 200
    _, kwargs = fake_service.calls[-1]
    assert kwargs["changes"] == {
        "birth_date": None,
        "death_date": None,
        "birth_place": None,
        "death_place": None,
        "notes": None,
        "position": None,
    }
    payload = cleared.json()["person"]
    assert payload["birth_date"] is None
    assert payload["death_date"] is None
    assert payload["birth_place"] is None
    assert payload["death_place"] is None
    assert payload["notes"] is None
    assert payload["position"] is None


async def test_patch_person_empty_and_unknown_fields(app: FastAPI) -> None:
    created = await post(app, "/api/v1/trees", json={})
    person_id = created.json()["root_person"]["id"]

    empty = await patch(app, f"/api/v1/persons/{person_id}", json={})
    assert empty.status_code == 200
    assert empty.json()["undo_token"]

    unknown = await patch(
        app, f"/api/v1/persons/{person_id}", json={"unknown": "x"}
    )
    assert unknown.status_code == 422
    assert unknown.headers["content-type"].startswith("application/problem+json")

    null_name = await patch(
        app, f"/api/v1/persons/{person_id}", json={"display_name": None}
    )
    assert null_name.status_code == 422
    null_gender = await patch(
        app, f"/api/v1/persons/{person_id}", json={"gender": None}
    )
    assert null_gender.status_code == 422
    bad_gender = await patch(
        app, f"/api/v1/persons/{person_id}", json={"gender": "invalid"}
    )
    assert bad_gender.status_code == 422
    bad_date = await patch(
        app,
        f"/api/v1/persons/{person_id}",
        json={"birth_date": {"raw": ""}},
    )
    assert bad_date.status_code == 422


async def test_quick_create_validation_and_variants(app: FastAPI) -> None:
    created = await post(app, "/api/v1/trees", json={})
    tree_id = created.json()["tree"]["id"]
    root_id = created.json()["root_person"]["id"]

    missing_relation = await post(
        app,
        f"/api/v1/trees/{tree_id}/persons/quick",
        json={"display_name": "X", "relative_to_person_id": root_id},
    )
    assert missing_relation.status_code == 422
    assert missing_relation.headers["content-type"].startswith(
        "application/problem+json"
    )
    bad_relation = await post(
        app,
        f"/api/v1/trees/{tree_id}/persons/quick",
        json={
            "display_name": "X",
            "relative_to_person_id": root_id,
            "relation_kind": "sibling",
        },
    )
    assert bad_relation.status_code == 422
    bad_uuid = await post(
        app,
        f"/api/v1/trees/{tree_id}/persons/quick",
        json={"relative_to_person_id": "bad", "relation_kind": "child"},
    )
    assert bad_uuid.status_code == 422
    extra = await post(
        app, f"/api/v1/trees/{tree_id}/persons/quick", json={"bogus": 1}
    )
    assert extra.status_code == 422
    null_relative_without_kind = await post(
        app,
        f"/api/v1/trees/{tree_id}/persons/quick",
        json={"relative_to_person_id": None, "relation_kind": None},
    )
    assert null_relative_without_kind.status_code == 201
    assert null_relative_without_kind.json()["union"] is None
    assert null_relative_without_kind.json()["links"] == []
    assert null_relative_without_kind.json()["person"]["display_name"] == "Sin nombre"

    for relation in ("parent", "partner", "child"):
        response = await post(
            app,
            f"/api/v1/trees/{tree_id}/persons/quick",
            json={
                "display_name": f"Rel {relation}",
                "position": {"x": 1, "y": 2},
                "relative_to_person_id": root_id,
                "relation_kind": relation,
            },
        )
        assert response.status_code == 201
        body = response.json()
        assert body["union"] is not None
        assert len(body["links"]) >= 1
        assert body["undo_token"]
        assert body["person"]["position"] == {"x": 1.0, "y": 2.0}


async def test_create_and_delete_link_endpoints(app: FastAPI) -> None:
    tree = (await post(app, "/api/v1/trees", json={})).json()["tree"]
    tree_id = tree["id"]
    a = (await post(app, f"/api/v1/trees/{tree_id}/persons/quick", json={})).json()[
        "person"
    ]
    b = (await post(app, f"/api/v1/trees/{tree_id}/persons/quick", json={})).json()[
        "person"
    ]

    partner = await post(
        app,
        f"/api/v1/trees/{tree_id}/links",
        json={"kind": "partner", "person_id": a["id"], "other_person_id": b["id"]},
    )
    assert partner.status_code == 201
    body = partner.json()
    assert set(body) == {"link", "union", "undo_token"}
    assert body["link"]["kind"] == "partner"
    assert body["union"]["partners"] == [a["id"], b["id"]]

    parent_child = await post(
        app,
        f"/api/v1/trees/{tree_id}/links",
        json={
            "kind": "parent_child",
            "person_id": a["id"],
            "other_person_id": b["id"],
        },
    )
    assert parent_child.status_code == 201
    assert parent_child.json()["link"]["kind"] == "parent_child"
    assert parent_child.json()["union"]["partners"] == [a["id"]]
    assert parent_child.json()["union"]["children"] == [b["id"]]

    bad_kind = await post(
        app,
        f"/api/v1/trees/{tree_id}/links",
        json={"kind": "sibling", "person_id": a["id"], "other_person_id": b["id"]},
    )
    assert bad_kind.status_code == 422
    extra = await post(
        app,
        f"/api/v1/trees/{tree_id}/links",
        json={
            "kind": "partner",
            "person_id": a["id"],
            "other_person_id": b["id"],
            "extra": 1,
        },
    )
    assert extra.status_code == 422

    link_id = body["link"]["id"]
    deleted = await delete(app, f"/api/v1/trees/{tree_id}/links/{link_id}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted_link_id"] == link_id
    assert deleted.json()["undo_token"]


async def test_undo_endpoint_and_action_enum(app: FastAPI, fake_service: FakeTreeService) -> None:
    tree_id = (await post(app, "/api/v1/trees", json={})).json()["tree"]["id"]
    for action in (
        "quick_create",
        "update_person",
        "delete_person",
        "create_link",
        "delete_link",
        "merge_persons",
    ):
        fake_service.default_undo_action = action
        response = await post(app, f"/api/v1/trees/{tree_id}/undo/token-{action}")
        assert response.status_code == 200
        assert response.json() == {
            "undone": True,
            "action": action,
            "tree_id": tree_id,
        }

    empty_token = await post(app, f"/api/v1/trees/{tree_id}/undo/")
    assert empty_token.status_code in {404, 405}
    bad_tree = await post(app, "/api/v1/trees/not-a-uuid/undo/token")
    assert bad_tree.status_code == 422


async def test_problem_title_fallback_for_unknown_status() -> None:
    assert http_errors._status_title(999) == "Error"


@pytest.mark.parametrize(
    ("error", "status", "title", "code"),
    [
        (NotFoundError("Tree not found"), 404, "Not Found", "not_found"),
        (ValidationError("Invalid"), 422, "Unprocessable Entity", "validation_error"),
        (
            AncestryCycleError("Cycle"),
            409,
            "Conflict",
            "ancestry_cycle",
        ),
        (
            SelfRelationshipError("Self"),
            422,
            "Unprocessable Entity",
            "self_relationship",
        ),
        (
            ChronologicalInconsistencyError("Chrono"),
            422,
            "Unprocessable Entity",
            "chronological_inconsistency",
        ),
        (
            ConflictError("Already consumed", code="undo_consumed"),
            409,
            "Conflict",
            "undo_consumed",
        ),
        (
            ConflictError("Expired", code="undo_expired"),
            409,
            "Conflict",
            "undo_expired",
        ),
        (TreeMismatchError("Mismatch"), 409, "Conflict", "tree_mismatch"),
        (DomainError("Other"), 422, "Unprocessable Entity", "domain_error"),
    ],
)
async def test_domain_errors_map_to_problem_details(
    app_factory: Any,
    error: Exception,
    status: int,
    title: str,
    code: str,
) -> None:
    service = FakeTreeService()
    service.errors["get_tree"] = error
    app = app_factory(tree_service=service)

    response = await get(app, f"/api/v1/trees/{uuid4()}")

    body = _assert_problem(
        response,
        status=status,
        title=title,
        code=code,
        detail=str(error),
    )
    assert body["instance"].startswith("/api/v1/trees/")
    assert response.headers["X-Correlation-ID"]


async def test_domain_error_from_each_endpoint_family(
    app_factory: Any, fake_service: FakeTreeService
) -> None:
    app = app_factory()
    fake_service.errors["update_person"] = ValidationError("Bad field")
    response = await patch(
        app, f"/api/v1/persons/{uuid4()}", json={"notes": "x"}
    )
    _assert_problem(
        response,
        status=422,
        title="Unprocessable Entity",
        code="validation_error",
        detail="Bad field",
    )
    fake_service.errors["create_link"] = AncestryCycleError("Cycle")
    response = await post(
        app,
        f"/api/v1/trees/{uuid4()}/links",
        json={"kind": "parent_child", "person_id": str(uuid4()), "other_person_id": str(uuid4())},
    )
    _assert_problem(response, status=409, title="Conflict", code="ancestry_cycle")
    fake_service.errors["undo"] = ConflictError("Used", code="undo_consumed")
    response = await post(app, f"/api/v1/trees/{uuid4()}/undo/tok")
    _assert_problem(response, status=409, title="Conflict", code="undo_consumed")


async def test_problem_details_schema_accepts_code() -> None:
    model = ProblemDetails(
        type="about:blank",
        title="Conflict",
        status=409,
        detail="d",
        instance="/x",
        code="ancestry_cycle",
        errors=[{"loc": ["body"], "msg": "m", "type": "t"}],
    )
    assert model.code == "ancestry_cycle"


def test_update_person_request_fields_set_and_validation() -> None:
    req = UpdatePersonRequest(notes=None)
    assert req.model_fields_set == {"notes"}
    assert req.notes is None
    with pytest.raises(ValueError):
        UpdatePersonRequest(display_name=None)
    with pytest.raises(ValueError):
        UpdatePersonRequest(gender=None)
    with pytest.raises(ValueError):
        UpdatePersonRequest(bogus=1)  # type: ignore[call-arg]


def test_fuzzy_date_and_person_schema_validation() -> None:
    from tree_app.infrastructure.http.schemas import (
        FuzzyDate as FuzzyDateSchema,
    )
    from tree_app.infrastructure.http.schemas import (
        FuzzyDatePrecision as SchemaPrecision,
    )
    from tree_app.infrastructure.http.schemas import (
        FuzzyDateQualifier as SchemaQualifier,
    )
    from tree_app.infrastructure.http.schemas import Point as PointSchema
    from tree_app.infrastructure.http.schemas import QuickCreatePersonRequest

    schema = FuzzyDateSchema(
        raw="1900-05",
        qualifier=SchemaQualifier.ABOUT,
        precision=SchemaPrecision.MONTH,
        year=1900,
        month=5,
        day=None,
        end_year=None,
        end_month=None,
        end_day=None,
    )
    assert schema.raw == "1900-05"
    with pytest.raises(ValueError):
        FuzzyDateSchema(raw="")
    with pytest.raises(ValueError):
        FuzzyDateSchema(raw="1900", month=13)
    with pytest.raises(ValueError):
        FuzzyDateSchema(raw="1900", day=32)
    with pytest.raises(ValueError):
        FuzzyDateSchema(raw="1900", end_day=40)
    with pytest.raises(ValueError):
        PointSchema(x=1, y=2, z=3)  # type: ignore[call-arg]
    with pytest.raises(ValueError):
        QuickCreatePersonRequest(relative_to_person_id=uuid4())


async def test_domain_converter_edge_cases() -> None:
    from tree_app.infrastructure.http.converters import (
        fuzzy_date_from_schema,
        fuzzy_date_to_schema,
        gender_from_schema,
        link_to_schema,
        person_to_schema,
        point_from_schema,
        point_to_schema,
        tree_to_schema,
        union_to_schema,
    )
    from tree_app.infrastructure.http.schemas import FuzzyDate as FuzzyDateSchema
    from tree_app.infrastructure.http.schemas import Gender as GenderSchema
    from tree_app.infrastructure.http.schemas import Point as PointSchema

    assert fuzzy_date_from_schema(None) is None
    assert point_from_schema(None) is None
    parsed = fuzzy_date_from_schema(FuzzyDateSchema(raw="1900"))
    assert parsed == FuzzyDate.parse("1900")
    assert fuzzy_date_to_schema(parsed) == FuzzyDateSchema(
        raw="1900",
        qualifier="exact",
        precision="year",
        year=1900,
        month=None,
        day=None,
        end_year=None,
        end_month=None,
        end_day=None,
    )
    assert gender_from_schema(GenderSchema.MALE) is Gender.MALE
    assert point_from_schema(PointSchema(x=1, y=2)) == Point(1, 2)
    assert point_to_schema(Point(1, 2)) == PointSchema(x=1, y=2)
    unknown_date = FuzzyDateSchema(
        raw="sometime",
        qualifier="unknown",
        precision="unknown",
        year=None,
        month=None,
        day=None,
        end_year=None,
        end_month=None,
        end_day=None,
    )
    assert fuzzy_date_to_schema(FuzzyDate.parse("sometime")) == unknown_date

    tree = Tree(id=uuid4(), name="T", created_at=NOW, updated_at=NOW)
    assert tree_to_schema(tree).id == tree.id
    person = Person.create(tree.id, "Ana", now=NOW)
    person_schema = person_to_schema(person, Settings(_env_file=None))
    assert person_schema.is_living is True
    union = Union.create(tree.id, partners=[person.id], children=[uuid4()], now=NOW)
    union_schema = union_to_schema(union)
    assert union_schema.partners == [person.id]
    link = LinkView(
        id="partner:x:y:z",
        tree_id=tree.id,
        kind="partner",
        source_person_id=person.id,
        target_person_id=uuid4(),
        union_id=union.id,
    )
    assert link_to_schema(link).kind == "partner"


async def test_wiring_default_resources_are_lazy_and_disposed() -> None:
    app = create_app(settings=Settings(_env_file=None))
    resources = app.state.database_resources
    assert resources is not None
    assert app.state.tree_service is resources.tree_service
    assert resources.gedcom_service is not None
    assert app.state.gedcom_service is resources.gedcom_service
    assert app.state.resolution_service is resources.resolution_service

    disposed = False

    class _TrackedResources:
        async def dispose(self) -> None:
            nonlocal disposed
            disposed = True

    app.state.database_resources = _TrackedResources()
    async with app.router.lifespan_context(app):
        pass
    assert disposed is True


async def test_wiring_without_database_url_does_not_build_resources() -> None:
    app = create_app(settings=Settings(_env_file=None, database_url=""))
    assert app.state.database_resources is None
    assert app.state.tree_service is None
    async with app.router.lifespan_context(app):
        pass


def test_wiring_injected_tree_service_has_no_resources(
    fake_service: FakeTreeService,
) -> None:
    app = create_app(
        settings=Settings(_env_file=None),
        readiness_service=ReadinessService([]),
        tree_service=fake_service,
    )
    assert app.state.tree_service is fake_service
    assert app.state.database_resources is None


async def test_wiring_injected_service_is_used(app: FastAPI, fake_service: FakeTreeService) -> None:
    assert app.state.tree_service is fake_service
    response = await post(app, "/api/v1/trees", json={})
    assert response.status_code == 201
    assert fake_service.calls
    assert isinstance(app.state.tree_service, FakeTreeService)
    assert not isinstance(app.state.tree_service, TreeService)


async def test_handlers_reject_wrong_exception_type(app: FastAPI) -> None:
    # Handlers gracefully fall back to the unhandled error response when misused.
    from starlette.requests import Request

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/x",
        "headers": [],
        "query_string": b"",
        "server": ("testserver", 80),
        "scheme": "http",
    }
    request = Request(scope)
    response = await http_errors.http_exception_handler(request, RuntimeError("x"))
    assert response.status_code == 500
    response = await http_errors.validation_exception_handler(request, RuntimeError("x"))
    assert response.status_code == 500
    response = await http_errors.api_problem_handler(request, RuntimeError("x"))
    assert response.status_code == 500
    response = await http_errors.domain_exception_handler(request, RuntimeError("x"))
    assert response.status_code == 500
    response = await http_errors.external_provider_error_handler(
        request, RuntimeError("x")
    )
    assert response.status_code == 500


async def test_api_problem_handler_includes_code(app: FastAPI) -> None:
    from tree_app.infrastructure.http.errors import ApiProblem

    @app.get("/api/v1/_problem")
    async def raise_problem() -> None:
        raise ApiProblem(
            status=429,
            title="Too Many Requests",
            detail="Slow down",
            code="rate_limited",
            instance="/custom",
        )

    response = await get(app, "/api/v1/_problem")
    body = _assert_problem(
        response,
        status=429,
        title="Too Many Requests",
        code="rate_limited",
        detail="Slow down",
    )
    assert body["instance"] == "/custom"


async def test_no_content_type_or_auth_required(app: FastAPI) -> None:
    response = await get(app, "/api/v1/trees")
    assert response.status_code == 200
    assert "security" not in response.json()
    assert response.headers["X-Correlation-ID"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_path_parameter_validation_constraints_in_openapi(app: FastAPI) -> None:
    spec = app.openapi()
    delete_link = spec["paths"]["/api/v1/trees/{tree_id}/links/{link_id}"]["delete"]
    link_param = next(
        p for p in delete_link["parameters"] if p["name"] == "link_id"
    )
    assert link_param["schema"]["minLength"] == 1
    assert link_param["schema"]["maxLength"] == 512
    undo = spec["paths"]["/api/v1/trees/{tree_id}/undo/{undo_token}"]["post"]
    token_param = next(p for p in undo["parameters"] if p["name"] == "undo_token")
    assert token_param["schema"]["maxLength"] == 128
    subgraph = spec["paths"]["/api/v1/trees/{tree_id}/subgraph"]["get"]
    depth_param = next(p for p in subgraph["parameters"] if p["name"] == "depth")
    assert depth_param["schema"]["minimum"] == 1
    assert depth_param["schema"]["maximum"] == 12


def test_fake_service_helpers_cover_fallbacks(fake_service: FakeTreeService) -> None:
    # Directly exercise convenience paths used by tests and schemathesis.
    assert fake_service._tree_for(uuid4()).name == "Mi árbol"
    fixed_id = uuid4()
    assert fake_service._person_for(fixed_id).display_name == "Sin nombre"
    assert fake_service._person_for(fixed_id).id == fixed_id
