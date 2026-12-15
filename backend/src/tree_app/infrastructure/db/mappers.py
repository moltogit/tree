"""Mapping helpers between domain entities and SQLAlchemy models."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from tree_app.domain.entities.person import Person
from tree_app.domain.entities.tree import Tree
from tree_app.domain.entities.union import Union
from tree_app.domain.value_objects.fuzzy_date import (
    FuzzyDate,
    FuzzyDatePrecision,
    FuzzyDateQualifier,
)
from tree_app.domain.value_objects.person_values import Gender, Point
from tree_app.infrastructure.db.models import PersonModel, TreeModel, UnionModel


def tree_to_domain(row: TreeModel) -> Tree:
    return Tree(
        id=row.id,
        name=row.name,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def write_tree(row: TreeModel, tree: Tree) -> None:
    row.id = tree.id
    row.name = tree.name
    row.created_at = tree.created_at
    row.updated_at = tree.updated_at


def _fuzzy_date_from_columns(
    *,
    raw: str | None,
    qualifier: str | None,
    precision: str | None,
    year: int | None,
    month: int | None,
    day: int | None,
    end_year: int | None,
    end_month: int | None,
    end_day: int | None,
) -> FuzzyDate | None:
    if raw is None:
        return None
    if qualifier is None or precision is None:
        return FuzzyDate.parse(raw)
    return FuzzyDate(
        raw=raw,
        qualifier=FuzzyDateQualifier(qualifier),
        precision=FuzzyDatePrecision(precision),
        year=year,
        month=month,
        day=day,
        end_year=end_year,
        end_month=end_month,
        end_day=end_day,
    )


def _write_fuzzy_date(
    row: PersonModel, person: Person, *, prefix: str, value: FuzzyDate | None
) -> None:
    setattr(row, f"{prefix}_raw", value.raw if value is not None else None)
    setattr(
        row,
        f"{prefix}_qualifier",
        value.qualifier.value if value is not None else None,
    )
    setattr(
        row,
        f"{prefix}_precision",
        value.precision.value if value is not None else None,
    )
    setattr(row, f"{prefix}_year", value.year if value is not None else None)
    setattr(row, f"{prefix}_month", value.month if value is not None else None)
    setattr(row, f"{prefix}_day", value.day if value is not None else None)
    setattr(
        row, f"{prefix}_end_year", value.end_year if value is not None else None
    )
    setattr(
        row, f"{prefix}_end_month", value.end_month if value is not None else None
    )
    setattr(row, f"{prefix}_end_day", value.end_day if value is not None else None)


def person_to_domain(row: PersonModel) -> Person:
    position: Point | None = None
    if row.position_x is not None and row.position_y is not None:
        position = Point(x=row.position_x, y=row.position_y)
    return Person(
        id=row.id,
        tree_id=row.tree_id,
        display_name=row.display_name,
        gender=Gender(row.gender),
        birth_date=_fuzzy_date_from_columns(
            raw=row.birth_date_raw,
            qualifier=row.birth_date_qualifier,
            precision=row.birth_date_precision,
            year=row.birth_date_year,
            month=row.birth_date_month,
            day=row.birth_date_day,
            end_year=row.birth_date_end_year,
            end_month=row.birth_date_end_month,
            end_day=row.birth_date_end_day,
        ),
        death_date=_fuzzy_date_from_columns(
            raw=row.death_date_raw,
            qualifier=row.death_date_qualifier,
            precision=row.death_date_precision,
            year=row.death_date_year,
            month=row.death_date_month,
            day=row.death_date_day,
            end_year=row.death_date_end_year,
            end_month=row.death_date_end_month,
            end_day=row.death_date_end_day,
        ),
        birth_place=row.birth_place,
        death_place=row.death_place,
        notes=row.notes,
        position=position,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def person_from_columns(row: Sequence[Any]) -> Person:
    """Build a Person from raw SQL columns in ``PERSONS_BY_TREE_SQL`` order."""
    position: Point | None = None
    if row[25] is not None and row[26] is not None:
        position = Point(x=row[25], y=row[26])
    return Person(
        id=row[0],
        tree_id=row[1],
        display_name=row[2],
        gender=Gender(row[3]),
        birth_date=_fuzzy_date_from_columns(
            raw=row[4],
            qualifier=row[5],
            precision=row[6],
            year=row[7],
            month=row[8],
            day=row[9],
            end_year=row[10],
            end_month=row[11],
            end_day=row[12],
        ),
        death_date=_fuzzy_date_from_columns(
            raw=row[13],
            qualifier=row[14],
            precision=row[15],
            year=row[16],
            month=row[17],
            day=row[18],
            end_year=row[19],
            end_month=row[20],
            end_day=row[21],
        ),
        birth_place=row[22],
        death_place=row[23],
        notes=row[24],
        position=position,
        created_at=row[27],
        updated_at=row[28],
    )


def write_person_fields(row: PersonModel, person: Person) -> None:
    row.id = person.id
    row.tree_id = person.tree_id
    row.display_name = person.display_name
    row.gender = person.gender.value
    _write_fuzzy_date(row, person, prefix="birth_date", value=person.birth_date)
    _write_fuzzy_date(row, person, prefix="death_date", value=person.death_date)
    row.birth_place = person.birth_place
    row.death_place = person.death_place
    row.notes = person.notes
    row.position_x = person.position.x if person.position is not None else None
    row.position_y = person.position.y if person.position is not None else None
    row.created_at = person.created_at
    row.updated_at = person.updated_at


def union_to_domain(
    row: UnionModel, partners: list[UUID], children: list[UUID]
) -> Union:
    return Union(
        id=row.id,
        tree_id=row.tree_id,
        partners=partners,
        children=children,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def union_from_columns(
    row: Sequence[Any], partners: list[UUID], children: list[UUID]
) -> Union:
    """Build a Union from raw SQL columns in ``UNIONS_BY_TREE_SQL`` order."""
    return Union(
        id=row[0],
        tree_id=row[1],
        partners=partners,
        children=children,
        created_at=row[2],
        updated_at=row[3],
    )


def write_union_fields(row: UnionModel, union: Union) -> None:
    row.id = union.id
    row.tree_id = union.tree_id
    row.created_at = union.created_at
    row.updated_at = union.updated_at
