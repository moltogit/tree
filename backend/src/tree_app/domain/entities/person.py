"""Person entity with tolerant profile fields and living estimation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID, uuid4

from tree_app.domain._common import ensure_utc, utc_now
from tree_app.domain.errors import ValidationError
from tree_app.domain.value_objects.fuzzy_date import FuzzyDate
from tree_app.domain.value_objects.person_values import (
    DEFAULT_DISPLAY_NAME,
    Gender,
    Point,
)

MAX_DISPLAY_NAME_LENGTH = 200
MAX_PLACE_LENGTH = 200
MAX_NOTES_LENGTH = 10000


def _validate_display_name(display_name: str) -> str:
    normalized = display_name.strip()
    if not normalized:
        raise ValidationError("Person display_name must not be empty")
    if len(normalized) > MAX_DISPLAY_NAME_LENGTH:
        raise ValidationError(
            "Person display_name must be at most "
            f"{MAX_DISPLAY_NAME_LENGTH} characters"
        )
    return normalized


def _validate_optional_text(value: str | None, max_length: int, field: str) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    if len(normalized) > max_length:
        raise ValidationError(f"Person {field} must be at most {max_length} characters")
    return normalized


@dataclass(slots=True, kw_only=True)
class Person:
    """A person belonging to a tree."""

    id: UUID
    tree_id: UUID
    display_name: str
    gender: Gender = Gender.UNKNOWN
    birth_date: FuzzyDate | None = None
    death_date: FuzzyDate | None = None
    birth_place: str | None = None
    death_place: str | None = None
    notes: str | None = None
    position: Point | None = None
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        self.display_name = _validate_display_name(self.display_name)
        self.birth_place = _validate_optional_text(
            self.birth_place, MAX_PLACE_LENGTH, "birth_place"
        )
        self.death_place = _validate_optional_text(
            self.death_place, MAX_PLACE_LENGTH, "death_place"
        )
        self.notes = _validate_optional_text(self.notes, MAX_NOTES_LENGTH, "notes")
        self.created_at = ensure_utc(self.created_at)
        self.updated_at = ensure_utc(self.updated_at)

    @classmethod
    def create(
        cls,
        tree_id: UUID,
        display_name: str | None = None,
        *,
        gender: Gender = Gender.UNKNOWN,
        birth_date: FuzzyDate | None = None,
        death_date: FuzzyDate | None = None,
        birth_place: str | None = None,
        death_place: str | None = None,
        notes: str | None = None,
        position: Point | None = None,
        now: datetime | None = None,
        person_id: UUID | None = None,
    ) -> Person:
        """Build a person; missing/blank display_name becomes 'Sin nombre'."""
        if display_name is None or not display_name.strip():
            display_name = DEFAULT_DISPLAY_NAME
        timestamp = ensure_utc(now) if now is not None else utc_now()
        identifier = person_id if person_id is not None else uuid4()
        return cls(
            id=identifier,
            tree_id=tree_id,
            display_name=display_name,
            created_at=timestamp,
            updated_at=timestamp,
            gender=gender,
            birth_date=birth_date,
            death_date=death_date,
            birth_place=birth_place,
            death_place=death_place,
            notes=notes,
            position=position,
        )

    def is_living(self, age_years: int = 100, as_of: date | None = None) -> bool:
        """Conservative living estimate: only a known death date rules it out."""
        if self.death_date is not None:
            return False
        if self.birth_date is None or self.birth_date.year is None:
            return True
        reference = as_of if as_of is not None else date.today()
        return self.birth_date.year > reference.year - age_years

    def rename(self, display_name: str, now: datetime | None = None) -> None:
        """Validate and apply a new display name, refreshing ``updated_at``."""
        validated = _validate_display_name(display_name)
        self.display_name = validated
        self.updated_at = ensure_utc(now) if now is not None else utc_now()
