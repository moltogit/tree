from pydantic import BaseModel

from tests.fakes import get, post
from tree_app.application.services.readiness import ReadinessService
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.http import create_app


class _Payload(BaseModel):
    age: int


def _app() -> object:
    return create_app(
        settings=Settings(_env_file=None),
        readiness_service=ReadinessService([]),
    )


async def test_not_found_returns_problem_details() -> None:
    app = _app()

    response = await get(app, "/api/v1/does-not-exist")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json() == {
        "type": "about:blank",
        "title": "Not Found",
        "status": 404,
        "detail": "Not Found",
        "instance": "/api/v1/does-not-exist",
    }


async def test_validation_error_returns_422_with_errors() -> None:
    app = _app()

    async def validate(payload: _Payload) -> dict[str, int]:
        return {"age": payload.age}

    from fastapi import FastAPI

    assert isinstance(app, FastAPI)
    app.add_api_route("/api/v1/_validate", validate, methods=["POST"])

    response = await post(app, "/api/v1/_validate", json={"age": "not-an-int"})

    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["type"] == "about:blank"
    assert body["title"] == "Unprocessable Entity"
    assert body["status"] == 422
    assert body["instance"] == "/api/v1/_validate"
    assert isinstance(body["errors"], list)
    assert body["errors"][0]["location"] == ["body", "age"]
    assert "message" in body["errors"][0]
    assert body["errors"][0]["type"] == "int_parsing"


async def test_validation_list_body_error_location_is_normalized() -> None:
    app = _app()

    async def validate(payload: list[_Payload]) -> dict[str, int]:
        return {"count": len(payload)}

    from fastapi import FastAPI

    assert isinstance(app, FastAPI)
    app.add_api_route("/api/v1/_validate-list", validate, methods=["POST"])

    response = await post(app, "/api/v1/_validate-list", json=[{"age": 1}, {"age": "bad"}])

    assert response.status_code == 422
    assert response.json()["errors"][0]["location"] == ["body", "1", "age"]


async def test_unhandled_exception_returns_problem_details_500() -> None:
    app = _app()

    async def explode() -> dict[str, str]:
        raise RuntimeError("boom")

    from fastapi import FastAPI

    assert isinstance(app, FastAPI)
    app.add_api_route("/api/v1/_explode", explode, methods=["GET"])

    response = await get(app, "/api/v1/_explode")

    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.headers["X-Correlation-ID"]
    assert response.json() == {
        "type": "about:blank",
        "title": "Internal Server Error",
        "status": 500,
        "detail": "An unexpected error occurred",
        "instance": "/api/v1/_explode",
    }


async def test_method_not_allowed_returns_problem_details() -> None:
    app = _app()

    response = await post(app, "/api/v1/health", json={})

    assert response.status_code == 405
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["title"] == "Method Not Allowed"
    assert body["status"] == 405
