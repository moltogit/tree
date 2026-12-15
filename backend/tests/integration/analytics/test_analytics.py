"""Real PostgreSQL integration tests for analytics service and HTTP routes."""

from __future__ import annotations

import unicodedata
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI

from tests.contract.http_helpers import get
from tests.fakes import FakeChecker
from tree_app.application.services.analytics_service import AnalyticsService
from tree_app.application.services.graph_service import TreeService
from tree_app.application.services.readiness import ReadinessService
from tree_app.domain import FuzzyDate, Gender
from tree_app.domain.value_objects.readiness import CheckState
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.wiring import DatabaseResources
from tree_app.infrastructure.http import create_app


@pytest.fixture
def analytics_app(
    db: DatabaseResources, database_url: str
) -> FastAPI:
    settings = Settings(
        env="test",
        database_url=database_url,
        database_pool_size=2,
        database_echo=False,
    )
    return create_app(
        settings=settings,
        readiness_service=ReadinessService(
            [FakeChecker("database", CheckState.OK)]
        ),
        tree_service=db.tree_service,
    )


def _fold(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.casefold())
    return "".join(
        character
        for character in decomposed
        if unicodedata.category(character) != "Mn"
    )


async def _set_profile(
    service: TreeService,
    person_id: UUID,
    *,
    name: str,
    gender: Gender,
    birth: str | None = None,
    death: str | None = None,
    birth_place: str | None = None,
    death_place: str | None = None,
) -> None:
    changes: dict[str, object] = {
        "display_name": name,
        "gender": gender,
        "birth_place": birth_place,
        "death_place": death_place,
    }
    if birth is not None:
        changes["birth_date"] = FuzzyDate.parse(birth)
    if death is not None:
        changes["death_date"] = FuzzyDate.parse(death)
    await service.update_person(person_id, changes)


async def _standalone(
    service: TreeService,
    tree_id: UUID,
    *,
    name: str,
    gender: Gender,
    birth: str | None = None,
    death: str | None = None,
    birth_place: str | None = None,
    death_place: str | None = None,
) -> UUID:
    result = await service.quick_create_person(tree_id, display_name=name)
    person_id = result.person.id
    await _set_profile(
        service,
        person_id,
        name=name,
        gender=gender,
        birth=birth,
        death=death,
        birth_place=birth_place,
        death_place=death_place,
    )
    return person_id


async def _child(
    service: TreeService,
    tree_id: UUID,
    parent_id: UUID,
    *,
    name: str,
    gender: Gender,
    birth: str | None = None,
    death: str | None = None,
    birth_place: str | None = None,
    death_place: str | None = None,
) -> UUID:
    result = await service.quick_create_person(
        tree_id,
        display_name=name,
        relative_to_person_id=parent_id,
        relation_kind="child",
    )
    person_id = result.person.id
    await _set_profile(
        service,
        person_id,
        name=name,
        gender=gender,
        birth=birth,
        death=death,
        birth_place=birth_place,
        death_place=death_place,
    )
    return person_id


async def _build_family(
    service: TreeService,
) -> tuple[UUID, dict[str, UUID]]:
    tree = await service.create_tree(name="Familia Analítica", create_root_person=False)
    tree_id = tree.tree.id

    # Generation 1: Carlos has two marriages (María and Rosa).
    carlos = await _standalone(
        service,
        tree_id,
        name="Carlos",
        gender=Gender.MALE,
        birth="ABT 1920",
        death="1980",
        birth_place="Córdoba",
        death_place="Córdoba",
    )
    maria = await _standalone(
        service,
        tree_id,
        name="María",
        gender=Gender.FEMALE,
        birth="1922",
        death="BET 1990 AND 1995",
        birth_place="cordoba",
        death_place="Rosario",
    )
    rosa = await _standalone(
        service,
        tree_id,
        name="Rosa",
        gender=Gender.FEMALE,
        birth="1925",
        birth_place="  Rosario ",
    )
    await service.create_link(
        tree_id, kind="partner", person_id=carlos, other_person_id=maria
    )
    await service.create_link(
        tree_id, kind="partner", person_id=carlos, other_person_id=rosa
    )

    # Generation 2: Ana & Beto (Carlos+María), Luis (Carlos+Rosa), Pedro partner of Ana.
    ana = await _child(
        service,
        tree_id,
        maria,
        name="Ana",
        gender=Gender.FEMALE,
        birth="BET 1945 AND 1946",
        birth_place="CÓRDOBA",
    )
    beto = await _child(
        service,
        tree_id,
        maria,
        name="Beto",
        gender=Gender.MALE,
        birth="1948",
        birth_place="Córdoba",
    )
    luis = await _child(
        service,
        tree_id,
        rosa,
        name="Luis",
        gender=Gender.MALE,
        birth="1947-03",
        birth_place="rosario",
    )
    pedro = await _standalone(
        service,
        tree_id,
        name="Pedro",
        gender=Gender.MALE,
        birth="1943",
        birth_place="Buenos Aires",
    )
    await service.create_link(
        tree_id, kind="partner", person_id=ana, other_person_id=pedro
    )

    # Generation 3: Carla & Diego (Ana+Pedro), Elena (Beto).
    carla = await _child(
        service,
        tree_id,
        ana,
        name="Carla",
        gender=Gender.FEMALE,
        birth="1970",
        birth_place="Buenos Aires",
    )
    diego = await _child(
        service,
        tree_id,
        ana,
        name="Diego",
        gender=Gender.MALE,
        birth="1972",
        birth_place="Buenos Aires",
    )
    elena = await _child(
        service,
        tree_id,
        beto,
        name="Elena",
        gender=Gender.FEMALE,
        birth="1975",
        birth_place="Santa Fe",
    )

    # People without a birth place or without any dates.
    sofia = await _standalone(
        service,
        tree_id,
        name="Sofía",
        gender=Gender.FEMALE,
    )
    sin_fecha = await _standalone(
        service,
        tree_id,
        name="Sin Fecha",
        gender=Gender.UNKNOWN,
        birth="desconocida",
        birth_place="   ",
    )
    assert diego != luis
    return tree_id, {
        "carlos": carlos,
        "maria": maria,
        "rosa": rosa,
        "ana": ana,
        "beto": beto,
        "luis": luis,
        "pedro": pedro,
        "carla": carla,
        "diego": diego,
        "elena": elena,
        "sofia": sofia,
        "sin_fecha": sin_fecha,
    }


async def _kinship(
    app: FastAPI,
    tree_id: UUID,
    person_a_id: UUID,
    person_b_id: UUID,
) -> dict[str, object]:
    response = await get(
        app,
        f"/api/v1/trees/{tree_id}/analytics/kinship",
        params={
            "person_a_id": str(person_a_id),
            "person_b_id": str(person_b_id),
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_family_kinship_endpoint(
    analytics_app: FastAPI, db: DatabaseResources
) -> None:
    assert isinstance(analytics_app.state.analytics_service, AnalyticsService)
    tree_id, ids = await _build_family(db.tree_service)
    carlos, maria, ana, beto, luis = (
        ids["carlos"],
        ids["maria"],
        ids["ana"],
        ids["beto"],
        ids["luis"],
    )
    pedro, carla, elena, sofia = (
        ids["pedro"],
        ids["carla"],
        ids["elena"],
        ids["sofia"],
    )

    # Direct mother/daughter and father/child, both orientations.
    mother = await _kinship(analytics_app, tree_id, ana, carla)
    assert mother["related"] is True
    assert mother["degree"] == 1
    assert mother["relationship"] == "hija"
    assert mother["description"] == "Ana es madre de Carla"
    assert mother["path_person_ids"] == [str(ana), str(carla)]
    assert len(mother["path_link_ids"]) == 1

    daughter = await _kinship(analytics_app, tree_id, carla, ana)
    assert daughter["relationship"] == "madre"
    assert daughter["description"] == "Carla es hija de Ana"
    assert daughter["path_person_ids"] == [str(carla), str(ana)]

    father = await _kinship(analytics_app, tree_id, pedro, carla)
    assert father["relationship"] == "hija"
    assert father["description"] == "Pedro es padre de Carla"

    # Siblings share both parents; half-siblings share Carlos (shortest path 2).
    siblings = await _kinship(analytics_app, tree_id, ana, beto)
    assert siblings["relationship"] == "hermano"
    assert siblings["degree"] == 2
    assert siblings["description"] in (
        "Ana es hija de Carlos; Carlos es padre de Beto",
        "Ana es hija de María; María es madre de Beto",
    )

    half_siblings = await _kinship(analytics_app, tree_id, ana, luis)
    assert half_siblings["relationship"] == "hermano"
    assert half_siblings["degree"] == 2
    assert half_siblings["path_person_ids"][1] == str(carlos)
    assert half_siblings["description"] == (
        "Ana es hija de Carlos; Carlos es padre de Luis"
    )

    # Grandparents and grandchildren (path through second marriage child works).
    grandparent = await _kinship(analytics_app, tree_id, carlos, carla)
    assert grandparent["relationship"] == "nieta"
    assert grandparent["degree"] == 2
    assert grandparent["description"] == (
        "Carlos es padre de Ana; Ana es madre de Carla"
    )

    grandmother = await _kinship(analytics_app, tree_id, carla, maria)
    assert grandmother["relationship"] == "abuela"
    assert grandmother["degree"] == 2

    # Half-uncle (Luis, child of Carlos's second marriage) of Carla.
    uncle = await _kinship(analytics_app, tree_id, carla, luis)
    assert uncle["relationship"] == "tío"
    assert uncle["degree"] == 3
    assert uncle["path_person_ids"][0] == str(carla)
    assert uncle["path_person_ids"][-1] == str(luis)
    assert uncle["path_person_ids"][2] == str(carlos)

    # Cousins across the two generations.
    cousin = await _kinship(analytics_app, tree_id, carla, elena)
    assert cousin["relationship"] == "prima"
    assert cousin["degree"] == 4
    assert len(cousin["path_person_ids"]) == 5
    assert cousin["path_person_ids"][0] == str(carla)
    assert cousin["path_person_ids"][-1] == str(elena)
    assert "Carla es hija de Ana" in cousin["description"]

    # Partner and same-person / unrelated cases.
    partner = await _kinship(analytics_app, tree_id, carlos, maria)
    assert partner["relationship"] == "pareja"
    assert partner["description"] == "Carlos es pareja de María"
    assert partner["degree"] == 1

    same = await _kinship(analytics_app, tree_id, sofia, sofia)
    assert same["related"] is True
    assert same["relationship"] == "misma persona"
    assert same["description"] == "Es la misma persona"
    assert same["degree"] is None
    assert same["path_person_ids"] == [str(sofia)]
    assert same["path_link_ids"] == []

    unrelated = await _kinship(analytics_app, tree_id, sofia, carla)
    assert unrelated["related"] is False
    assert unrelated["relationship"] == "sin parentesco"
    assert unrelated["description"] == "No se encontró parentesco en el árbol"
    assert unrelated["degree"] is None
    assert unrelated["path_person_ids"] == []
    assert unrelated["path_link_ids"] == []

    # Soft-deleted persons leave the active subgraph and become 404.
    await db.tree_service.delete_person(sofia)
    missing_after_delete = await get(
        analytics_app,
        f"/api/v1/trees/{tree_id}/analytics/kinship",
        params={"person_a_id": str(sofia), "person_b_id": str(carla)},
    )
    assert missing_after_delete.status_code == 404
    assert missing_after_delete.json()["code"] == "person_not_found"


async def test_timeline_and_origins_endpoints(
    analytics_app: FastAPI, db: DatabaseResources
) -> None:
    tree_id, ids = await _build_family(db.tree_service)
    carlos, maria, rosa = ids["carlos"], ids["maria"], ids["rosa"]
    ana, beto, luis = ids["ana"], ids["beto"], ids["luis"]
    pedro, carla, diego, elena = (
        ids["pedro"],
        ids["carla"],
        ids["diego"],
        ids["elena"],
    )
    sofia, sin_fecha = ids["sofia"], ids["sin_fecha"]

    timeline = await get(
        analytics_app, f"/api/v1/trees/{tree_id}/analytics/timeline"
    )
    assert timeline.status_code == 200
    body = timeline.json()
    events = body["events"]
    assert set(body) == {"events"}
    assert len(events) == 13
    assert [event["year"] for event in events] == [
        1920,
        1922,
        1925,
        1943,
        1945,
        1947,
        1948,
        1970,
        1972,
        1975,
        1980,
        1990,
        None,
    ]
    assert events[0]["id"] == f"birth:{carlos}"
    assert events[0]["label"] == "Nacimiento de Carlos"
    assert events[0]["place"] == "Córdoba"
    assert events[0]["type"] == "birth"
    assert events[1]["person_id"] == str(maria)
    assert events[1]["date_raw"] == "1922"
    assert events[2]["person_id"] == str(rosa)
    assert events[3]["person_id"] == str(pedro)
    assert events[4]["person_id"] == str(ana)
    assert events[4]["year"] == 1945  # start year of BETWEEN fuzzy date
    assert events[5]["person_id"] == str(luis)
    assert events[6]["person_id"] == str(beto)
    assert events[7]["person_id"] == str(carla)
    assert events[8]["person_id"] == str(diego)
    assert events[9]["person_id"] == str(elena)
    assert events[10]["id"] == f"death:{carlos}"
    assert events[10]["label"] == "Fallecimiento de Carlos"
    assert events[10]["place"] == "Córdoba"
    assert events[11]["id"] == f"death:{maria}"
    assert events[11]["year"] == 1990
    assert events[11]["place"] == "Rosario"
    assert events[12]["person_id"] == str(sin_fecha)
    assert events[12]["year"] is None
    assert events[12]["date_raw"] == "desconocida"
    # Sofía has no dates and produces no event.
    assert all(event["person_id"] != str(sofia) for event in events)

    origins = await get(
        analytics_app, f"/api/v1/trees/{tree_id}/analytics/origins"
    )
    assert origins.status_code == 200
    origins_body = origins.json()
    assert set(origins_body) == {"origins", "total_persons_with_place"}
    assert origins_body["total_persons_with_place"] == 10
    aggregates = origins_body["origins"]
    assert [
        (aggregate["count"], _fold(aggregate["place"]))
        for aggregate in aggregates
    ] == [
        (4, "cordoba"),
        (3, "buenos aires"),
        (2, "rosario"),
        (1, "santa fe"),
    ]
    cordoba, buenos_aires, rosario, santa_fe = aggregates
    assert set(cordoba["person_ids"]) == {
        str(carlos),
        str(maria),
        str(ana),
        str(beto),
    }
    assert set(buenos_aires["person_ids"]) == {
        str(pedro),
        str(carla),
        str(diego),
    }
    assert set(rosario["person_ids"]) == {str(rosa), str(luis)}
    assert santa_fe["person_ids"] == [str(elena)]
    all_ids = [
        person_id
        for aggregate in aggregates
        for person_id in aggregate["person_ids"]
    ]
    assert len(all_ids) == len(set(all_ids))
    assert str(sofia) not in all_ids
    assert str(sin_fecha) not in all_ids


async def test_analytics_http_validation_and_missing_resources(
    analytics_app: FastAPI, db: DatabaseResources
) -> None:
    created = await db.tree_service.create_tree(name="Vacío")
    tree_id = created.tree.id

    # Empty tree returns valid empty collections.
    timeline = await get(
        analytics_app, f"/api/v1/trees/{tree_id}/analytics/timeline"
    )
    assert timeline.status_code == 200
    assert timeline.json() == {"events": []}
    origins = await get(
        analytics_app, f"/api/v1/trees/{tree_id}/analytics/origins"
    )
    assert origins.status_code == 200
    assert origins.json() == {
        "origins": [],
        "total_persons_with_place": 0,
    }

    # Missing tree -> 404 not_found.
    missing_tree = uuid4()
    for path in ("timeline", "origins"):
        response = await get(
            analytics_app,
            f"/api/v1/trees/{missing_tree}/analytics/{path}",
        )
        assert response.status_code == 404
        assert response.json()["code"] == "not_found"

    missing_person_tree = await get(
        analytics_app,
        f"/api/v1/trees/{missing_tree}/analytics/kinship",
        params={"person_a_id": str(uuid4()), "person_b_id": str(uuid4())},
    )
    assert missing_person_tree.status_code == 404
    assert missing_person_tree.json()["code"] == "not_found"

    # Missing person in an existing tree -> 404 person_not_found.
    missing_person = await get(
        analytics_app,
        f"/api/v1/trees/{tree_id}/analytics/kinship",
        params={"person_a_id": str(uuid4()), "person_b_id": str(uuid4())},
    )
    assert missing_person.status_code == 404
    assert missing_person.json()["code"] == "person_not_found"

    # Missing/invalid query parameters -> 422.
    missing_query = await get(
        analytics_app,
        f"/api/v1/trees/{tree_id}/analytics/kinship",
        params={"person_a_id": str(uuid4())},
    )
    assert missing_query.status_code == 422
    assert missing_query.headers["content-type"].startswith(
        "application/problem+json"
    )
    invalid_uuid = await get(
        analytics_app,
        f"/api/v1/trees/{tree_id}/analytics/kinship",
        params={"person_a_id": "bad", "person_b_id": str(uuid4())},
    )
    assert invalid_uuid.status_code == 422
