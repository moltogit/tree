"""Unit tests for the GraphEvent outbox envelope."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

from tree_app.application.ports.outbox import GraphEvent, GraphEventType

_SCHEMA_PATH = (
    Path(__file__).resolve().parents[4]
    / "contracts"
    / "events"
    / "graph-events.json"
)


def _load_schema() -> dict[str, object]:
    return json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))


def test_event_types_match_contract_schema_exactly() -> None:
    schema = _load_schema()
    properties = schema["properties"]
    assert isinstance(properties, dict)
    type_schema = properties["type"]
    assert isinstance(type_schema, dict)
    assert [member.value for member in GraphEventType] == type_schema["enum"]


def test_create_defaults_and_to_dict_conform_to_envelope() -> None:
    tree_id = uuid4()
    event = GraphEvent.create(
        tree_id,
        GraphEventType.PERSON_CREATED,
        {"person_id": str(uuid4()), "person_ids": [str(uuid4())]},
    )
    data = event.to_dict()
    schema = _load_schema()
    required = set(schema["required"])  # type: ignore[arg-type]
    assert set(data) == required
    assert set(data) == {"id", "tree_id", "type", "occurred_at", "payload"}
    assert isinstance(data["payload"], dict)
    UUID(str(data["id"]))
    UUID(str(data["tree_id"]))
    parsed_occurred = datetime.fromisoformat(str(data["occurred_at"]))
    assert parsed_occurred.tzinfo is not None
    assert data["tree_id"] == str(tree_id)
    assert data["type"] == "person.created"


def test_event_normalizes_naive_and_offset_timestamps_to_utc() -> None:
    tree_id = uuid4()
    naive = datetime(2026, 5, 1, 12, 30, 0)
    event = GraphEvent.create(
        tree_id,
        GraphEventType.TREE_RESTORED,
        {"snapshot_id": str(uuid4())},
        occurred_at=naive,
    )
    assert event.occurred_at == datetime(2026, 5, 1, 12, 30, 0, tzinfo=UTC)

    offset = datetime(
        2026, 5, 1, 9, 30, 0, tzinfo=timezone(timedelta(hours=-3))
    )
    other = GraphEvent.create(
        tree_id,
        GraphEventType.GEDCOM_IMPORTED,
        {},
        occurred_at=offset,
        event_id=uuid4(),
    )
    assert other.occurred_at == datetime(2026, 5, 1, 12, 30, 0, tzinfo=UTC)
    assert other.to_dict()["occurred_at"] == "2026-05-01T12:30:00+00:00"


def test_payload_copy_is_defensive_and_all_contract_types_exist() -> None:
    payload: dict[str, object] = {"person_id": str(uuid4())}
    event = GraphEvent.create(
        uuid4(), GraphEventType.PERSON_UPDATED, payload
    )
    payload["person_id"] = "mutated"
    assert event.payload["person_id"] != "mutated"

    expected = {
        "person.created",
        "person.updated",
        "person.deleted",
        "link.created",
        "link.deleted",
        "persons.merged",
        "tree.restored",
        "gedcom.imported",
    }
    assert {member.value for member in GraphEventType} == expected
