from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from tree_app.application.link_ids import (
    MAX_LINK_ID_LENGTH,
    parse_link_id,
    try_parse_link_id,
)
from tree_app.application.serialization import (
    person_from_payload,
    person_to_payload,
    tree_snapshot_from_payload,
    tree_snapshot_to_payload,
    union_from_payload,
    union_list_from_payload,
    union_to_payload,
    uuid_list_from_payload,
)
from tree_app.domain import (
    FuzzyDate,
    FuzzyDatePrecision,
    FuzzyDateQualifier,
    Gender,
    Person,
    Point,
    TreeSnapshotPayload,
    Union,
    ValidationError,
)
from tree_app.infrastructure.db import link_ids as db_link_ids


def test_application_and_infrastructure_link_ids_are_consistent() -> None:
    union_id = uuid4()
    first = uuid4()
    second = uuid4()
    partner_id = db_link_ids.make_partner_link_id(union_id, first, second)
    assert partner_id == db_link_ids.make_partner_link_id(union_id, second, first)
    ordered = sorted((str(first), str(second)))
    assert partner_id == f"partner:{union_id}:{ordered[0]}:{ordered[1]}"
    parsed = parse_link_id(partner_id)
    assert parsed.kind == "partner"
    assert parsed.union_id == union_id
    assert {parsed.first_person_id, parsed.second_person_id} == {first, second}

    child_link = db_link_ids.make_parent_child_link_id(union_id, first, second)
    parsed_child = db_link_ids.parse_link_id(child_link)
    assert parsed_child.kind == "parent_child"
    assert parsed_child.first_person_id == first
    assert parsed_child.second_person_id == second
    assert len(partner_id) < MAX_LINK_ID_LENGTH

    for bad in ("", "bogus", "partner:x:y:z", "other:" + str(union_id) + f":{first}:{second}"):
        assert try_parse_link_id(bad) is None
        with pytest.raises(ValidationError):
            db_link_ids.parse_link_id(bad)


def test_person_and_union_snapshot_roundtrips_and_errors() -> None:
    now = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    fuzzy = FuzzyDate(
        raw="BET 1900 AND 1910",
        qualifier=FuzzyDateQualifier.BETWEEN,
        precision=FuzzyDatePrecision.MONTH,
        year=1900,
        month=5,
        day=None,
        end_year=1910,
        end_month=1,
        end_day=None,
    )
    person = Person(
        id=uuid4(),
        tree_id=uuid4(),
        display_name="Ana",
        gender=Gender.FEMALE,
        birth_date=fuzzy,
        death_date=FuzzyDate.parse("1980"),
        birth_place="Rosario",
        death_place="Córdoba",
        notes="notas",
        position=Point(1.5, 2.5),
        created_at=now,
        updated_at=now,
    )
    assert person_from_payload(person_to_payload(person)) == person
    assert person_from_payload(
        {**person_to_payload(person), "birth_date": None, "position": None}
    ).birth_date is None

    union = Union.create(
        person.tree_id,
        partners=[uuid4()],
        children=[uuid4()],
        now=now,
    )
    assert union_from_payload(union_to_payload(union)) == union
    assert union_list_from_payload([union_to_payload(union)]) == [union]
    assert uuid_list_from_payload([str(union.id)]) == [union.id]

    with pytest.raises(ValidationError):
        person_from_payload("not-a-dict")
    with pytest.raises(ValidationError):
        person_from_payload({**person_to_payload(person), "gender": "invalid"})
    with pytest.raises(ValidationError):
        person_from_payload({**person_to_payload(person), "id": "bad"})
    with pytest.raises(ValidationError):
        person_from_payload(
            {
                **person_to_payload(person),
                "birth_date": {**person_to_payload(person)["birth_date"], "qualifier": "x"},
            }
        )
    with pytest.raises(ValidationError):
        union_list_from_payload("bad")
    with pytest.raises(ValidationError):
        uuid_list_from_payload([123])
    with pytest.raises(ValidationError):
        uuid_list_from_payload(["bad"])
    with pytest.raises(ValidationError):
        union_from_payload({**union_to_payload(union), "partners": "bad"})
    with pytest.raises(ValidationError):
        person_from_payload({**person_to_payload(person), "created_at": "not-a-date"})
    with pytest.raises(ValidationError):
        person_from_payload({**person_to_payload(person), "display_name": 5})
    with pytest.raises(ValidationError):
        person_from_payload({**person_to_payload(person), "notes": 5})
    with pytest.raises(ValidationError):
        person_from_payload(
            {**person_to_payload(person), "position": {"x": "a", "y": 1}}
        )
    with pytest.raises(ValidationError):
        person_from_payload({**person_to_payload(person), "position": "bad"})
    with pytest.raises(ValidationError):
        person_from_payload({**person_to_payload(person), "birth_date": {"raw": "x"}})
    with pytest.raises(ValidationError):
        person_from_payload(
            {
                **person_to_payload(person),
                "birth_date": {
                    "raw": "1900",
                    "qualifier": "exact",
                    "precision": "year",
                    "year": "x",
                },
            }
        )


def test_tree_snapshot_payload_roundtrip_and_errors() -> None:
    now = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    tree_id = uuid4()
    ana = Person.create(tree_id, "Ana", now=now)
    beto = Person.create(tree_id, "Beto", now=now)
    union = Union.create(
        tree_id, partners=[ana.id, beto.id], now=now
    )
    payload = TreeSnapshotPayload.from_entities(
        tree_id, [ana, beto], [union]
    )
    encoded = tree_snapshot_to_payload(payload)
    assert encoded["version"] == 1
    assert encoded["tree_id"] == str(tree_id)
    decoded = tree_snapshot_from_payload(encoded)
    assert decoded == payload

    with pytest.raises(ValidationError):
        tree_snapshot_from_payload("not-a-dict")
    with pytest.raises(ValidationError):
        tree_snapshot_from_payload(
            {"tree_id": str(tree_id), "persons": "bad", "unions": []}
        )
    with pytest.raises(ValidationError):
        tree_snapshot_from_payload(
            {"tree_id": str(tree_id), "persons": [], "unions": "bad"}
        )
    with pytest.raises(ValidationError):
        tree_snapshot_from_payload(
            {"tree_id": str(uuid4()), "persons": encoded["persons"], "unions": []}
        )
