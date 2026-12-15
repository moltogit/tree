"""JSON-compatible snapshots used by undo entries."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from tree_app.domain.entities.person import Person
from tree_app.domain.entities.union import Union
from tree_app.domain.errors import ValidationError
from tree_app.domain.value_objects.fuzzy_date import (
    FuzzyDate,
    FuzzyDatePrecision,
    FuzzyDateQualifier,
)
from tree_app.domain.value_objects.person_values import Gender, Point
from tree_app.domain.versioning import TreeSnapshotPayload


def _as_mapping(value: object, label: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValidationError(f"{label} snapshot must be an object")
    result: dict[str, object] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise ValidationError(f"{label} snapshot keys must be strings")
        result[key] = item
    return result


def _as_str(data: dict[str, object], key: str, label: str) -> str:
    value = data.get(key)
    if not isinstance(value, str):
        raise ValidationError(f"{label}.{key} must be a string")
    return value


def _as_optional_str(data: dict[str, object], key: str, label: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{label}.{key} must be a string or null")
    return value


def _as_int(data: dict[str, object], key: str, label: str) -> int:
    value = data.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValidationError(f"{label}.{key} must be an integer")
    return value


def _as_optional_int(data: dict[str, object], key: str, label: str) -> int | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValidationError(f"{label}.{key} must be an integer or null")
    return value


def _as_float(data: dict[str, object], key: str, label: str) -> float:
    value = data.get(key)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValidationError(f"{label}.{key} must be a number")
    return float(value)


def _as_uuid(data: dict[str, object], key: str, label: str) -> UUID:
    text = _as_str(data, key, label)
    try:
        return UUID(text)
    except ValueError as exc:
        raise ValidationError(f"{label}.{key} must be a UUID") from exc


def _as_datetime(data: dict[str, object], key: str, label: str) -> datetime:
    text = _as_str(data, key, label)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValidationError(f"{label}.{key} must be an ISO datetime") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _fuzzy_date_to_payload(value: FuzzyDate | None) -> dict[str, object] | None:
    if value is None:
        return None
    return {
        "raw": value.raw,
        "qualifier": value.qualifier.value,
        "precision": value.precision.value,
        "year": value.year,
        "month": value.month,
        "day": value.day,
        "end_year": value.end_year,
        "end_month": value.end_month,
        "end_day": value.end_day,
    }


def _fuzzy_date_from_payload(value: object) -> FuzzyDate | None:
    if value is None:
        return None
    data = _as_mapping(value, "FuzzyDate")
    try:
        qualifier = FuzzyDateQualifier(_as_str(data, "qualifier", "FuzzyDate"))
        precision = FuzzyDatePrecision(_as_str(data, "precision", "FuzzyDate"))
    except ValueError as exc:
        raise ValidationError("FuzzyDate snapshot has invalid enum values") from exc
    return FuzzyDate(
        raw=_as_str(data, "raw", "FuzzyDate"),
        qualifier=qualifier,
        precision=precision,
        year=_as_optional_int(data, "year", "FuzzyDate"),
        month=_as_optional_int(data, "month", "FuzzyDate"),
        day=_as_optional_int(data, "day", "FuzzyDate"),
        end_year=_as_optional_int(data, "end_year", "FuzzyDate"),
        end_month=_as_optional_int(data, "end_month", "FuzzyDate"),
        end_day=_as_optional_int(data, "end_day", "FuzzyDate"),
    )


def person_to_payload(person: Person) -> dict[str, object]:
    """Serialize a person entity into a JSONB-friendly snapshot."""
    position: dict[str, object] | None = None
    if person.position is not None:
        position = {"x": person.position.x, "y": person.position.y}
    return {
        "id": str(person.id),
        "tree_id": str(person.tree_id),
        "display_name": person.display_name,
        "gender": person.gender.value,
        "birth_date": _fuzzy_date_to_payload(person.birth_date),
        "death_date": _fuzzy_date_to_payload(person.death_date),
        "birth_place": person.birth_place,
        "death_place": person.death_place,
        "notes": person.notes,
        "position": position,
        "created_at": person.created_at.isoformat(),
        "updated_at": person.updated_at.isoformat(),
    }


def person_from_payload(value: object) -> Person:
    """Reconstruct a person entity from an undo snapshot."""
    data = _as_mapping(value, "Person")
    position_value = data.get("position")
    position: Point | None = None
    if position_value is not None:
        position_data = _as_mapping(position_value, "Position")
        position = Point(
            x=_as_float(position_data, "x", "Position"),
            y=_as_float(position_data, "y", "Position"),
        )
    try:
        gender = Gender(_as_str(data, "gender", "Person"))
    except ValueError as exc:
        raise ValidationError("Person snapshot has invalid gender") from exc
    return Person(
        id=_as_uuid(data, "id", "Person"),
        tree_id=_as_uuid(data, "tree_id", "Person"),
        display_name=_as_str(data, "display_name", "Person"),
        gender=gender,
        birth_date=_fuzzy_date_from_payload(data.get("birth_date")),
        death_date=_fuzzy_date_from_payload(data.get("death_date")),
        birth_place=_as_optional_str(data, "birth_place", "Person"),
        death_place=_as_optional_str(data, "death_place", "Person"),
        notes=_as_optional_str(data, "notes", "Person"),
        position=position,
        created_at=_as_datetime(data, "created_at", "Person"),
        updated_at=_as_datetime(data, "updated_at", "Person"),
    )


def union_to_payload(union: Union) -> dict[str, object]:
    """Serialize a union entity into a JSONB-friendly snapshot."""
    return {
        "id": str(union.id),
        "tree_id": str(union.tree_id),
        "partners": [str(person_id) for person_id in union.partners],
        "children": [str(person_id) for person_id in union.children],
        "created_at": union.created_at.isoformat(),
        "updated_at": union.updated_at.isoformat(),
    }


def _uuid_list_from_payload(value: object, label: str) -> list[UUID]:
    if not isinstance(value, list):
        raise ValidationError(f"{label} must be a list of UUIDs")
    result: list[UUID] = []
    for item in value:
        if not isinstance(item, str):
            raise ValidationError(f"{label} must contain UUID strings")
        try:
            result.append(UUID(item))
        except ValueError as exc:
            raise ValidationError(f"{label} contains an invalid UUID") from exc
    return result


def union_from_payload(value: object) -> Union:
    """Reconstruct a union entity from an undo snapshot."""
    data = _as_mapping(value, "Union")
    return Union(
        id=_as_uuid(data, "id", "Union"),
        tree_id=_as_uuid(data, "tree_id", "Union"),
        partners=_uuid_list_from_payload(data.get("partners"), "Union.partners"),
        children=_uuid_list_from_payload(data.get("children"), "Union.children"),
        created_at=_as_datetime(data, "created_at", "Union"),
        updated_at=_as_datetime(data, "updated_at", "Union"),
    )


def uuid_list_from_payload(value: object) -> list[UUID]:
    """Decode a payload list of UUID strings."""
    return _uuid_list_from_payload(value, "uuids")


def union_list_from_payload(value: object) -> list[Union]:
    """Decode a payload list of union snapshots."""
    if not isinstance(value, list):
        raise ValidationError("unions snapshot must be a list")
    return [union_from_payload(item) for item in value]


def tree_snapshot_to_payload(payload: TreeSnapshotPayload) -> dict[str, object]:
    """Serialize a validated tree memento into a JSONB-friendly object."""
    return {
        "version": 1,
        "tree_id": str(payload.tree_id),
        "persons": [person_to_payload(person) for person in payload.persons],
        "unions": [union_to_payload(union) for union in payload.unions],
    }


def tree_snapshot_from_payload(value: object) -> TreeSnapshotPayload:
    """Decode and validate a persisted tree snapshot payload."""
    data = _as_mapping(value, "TreeSnapshot")
    tree_id = _as_uuid(data, "tree_id", "TreeSnapshot")
    persons_raw = data.get("persons")
    if not isinstance(persons_raw, list):
        raise ValidationError("TreeSnapshot.persons must be a list")
    unions_raw = data.get("unions")
    if not isinstance(unions_raw, list):
        raise ValidationError("TreeSnapshot.unions must be a list")
    persons = [person_from_payload(item) for item in persons_raw]
    unions = [union_from_payload(item) for item in unions_raw]
    return TreeSnapshotPayload(tree_id=tree_id, persons=persons, unions=unions)
