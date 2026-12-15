"""Chronological coherence specifications for persons and filiations."""

from tree_app.domain.entities.person import Person
from tree_app.domain.errors import ChronologicalInconsistencyError
from tree_app.domain.value_objects.fuzzy_date import FuzzyDate, FuzzyDatePrecision

_PRECISION_RANK = {
    FuzzyDatePrecision.UNKNOWN: 0,
    FuzzyDatePrecision.YEAR: 1,
    FuzzyDatePrecision.MONTH: 2,
    FuzzyDatePrecision.DAY: 3,
}


def _death_not_before_birth(birth: FuzzyDate, death: FuzzyDate) -> bool:
    """Compare birth and death using year first, then finer shared components."""
    if birth.year is None or death.year is None:
        return True
    if death.year < birth.year:
        return False
    if death.year > birth.year:
        return True

    birth_rank = _PRECISION_RANK[birth.precision]
    death_rank = _PRECISION_RANK[death.precision]
    if (
        birth_rank >= _PRECISION_RANK[FuzzyDatePrecision.MONTH]
        and death_rank >= _PRECISION_RANK[FuzzyDatePrecision.MONTH]
        and birth.month is not None
        and death.month is not None
    ):
        if death.month < birth.month:
            return False
        if death.month > birth.month:
            return True
        if (
            birth_rank >= _PRECISION_RANK[FuzzyDatePrecision.DAY]
            and death_rank >= _PRECISION_RANK[FuzzyDatePrecision.DAY]
            and birth.day is not None
            and death.day is not None
            and death.day < birth.day
        ):
            return False
    return True


class ChronologicalCoherenceSpecification:
    """Pure rules relating birth, death and filiation years."""

    @staticmethod
    def is_satisfied_by_person(person: Person) -> bool:
        """Return False only when a comparable death clearly precedes birth."""
        if person.birth_date is None or person.death_date is None:
            return True
        return _death_not_before_birth(person.birth_date, person.death_date)

    @classmethod
    def ensure_valid_person(cls, person: Person) -> None:
        """Raise ChronologicalInconsistencyError if death precedes birth."""
        if not cls.is_satisfied_by_person(person):
            raise ChronologicalInconsistencyError(
                "Death date cannot be before birth date"
            )

    @classmethod
    def ensure_valid_filiation(
        cls,
        parent: Person,
        child: Person,
        min_parent_age_years: int = 10,
    ) -> None:
        """Require parent to be born at least ``min_parent_age_years`` before child.

        Unknown birth years skip validation. No death-vs-child-birth check is
        applied in this domain specification.
        """
        parent_birth = parent.birth_date
        child_birth = child.birth_date
        if parent_birth is None or child_birth is None:
            return
        if parent_birth.year is None or child_birth.year is None:
            return
        if parent_birth.year > child_birth.year - min_parent_age_years:
            raise ChronologicalInconsistencyError(
                "Parent must be born at least "
                f"{min_parent_age_years} years before the child"
            )
