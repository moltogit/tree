"""Tolerant genealogical fuzzy date value object."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from tree_app.domain.errors import ValidationError

MAX_RAW_LENGTH = 120


class FuzzyDateQualifier(StrEnum):
    """Qualifier attached to a fuzzy genealogical date."""

    EXACT = "exact"
    ABOUT = "about"
    BEFORE = "before"
    AFTER = "after"
    BETWEEN = "between"
    UNKNOWN = "unknown"


class FuzzyDatePrecision(StrEnum):
    """Granularity represented by a fuzzy date."""

    YEAR = "year"
    MONTH = "month"
    DAY = "day"
    UNKNOWN = "unknown"


_DATE_BODY = r"\d{4}(?:-\d{1,2}(?:-\d{1,2})?)?"
_PLAIN_DATE_RE = re.compile(
    r"^(?P<year>\d{4})(?:-(?P<month>\d{1,2})(?:-(?P<day>\d{1,2}))?)?$"
)
_PREFIXED_DATE_RE = re.compile(
    rf"^(?P<prefix>ABT|BEF|AFT)\s+(?P<date>{_DATE_BODY})$", re.IGNORECASE
)
_BETWEEN_DATE_RE = re.compile(
    rf"^BET\s+(?P<start>{_DATE_BODY})\s+AND\s+(?P<end>{_DATE_BODY})$", re.IGNORECASE
)

_PREFIX_QUALIFIERS = {
    "ABT": FuzzyDateQualifier.ABOUT,
    "BEF": FuzzyDateQualifier.BEFORE,
    "AFT": FuzzyDateQualifier.AFTER,
}


def _normalize_raw(raw: str) -> str:
    normalized = " ".join(raw.split())
    if not normalized:
        raise ValidationError("FuzzyDate raw value must not be empty")
    if len(normalized) > MAX_RAW_LENGTH:
        raise ValidationError(
            f"FuzzyDate raw value must be at most {MAX_RAW_LENGTH} characters"
        )
    return normalized


def _validate_date_components(year: int | None, month: int | None, day: int | None) -> None:
    if month is not None and year is None:
        raise ValidationError("FuzzyDate month requires a year")
    if day is not None and month is None:
        raise ValidationError("FuzzyDate day requires a month")
    if month is not None and not 1 <= month <= 12:
        raise ValidationError("FuzzyDate month must be between 1 and 12")
    if day is not None and not 1 <= day <= 31:
        raise ValidationError("FuzzyDate day must be between 1 and 31")
    if year is not None and month is not None and day is not None:
        if not 1 <= year <= 9999:
            raise ValidationError("FuzzyDate year is out of range for a full date")
        try:
            date(year, month, day)
        except ValueError as exc:
            raise ValidationError("FuzzyDate is not a valid calendar date") from exc


def _parse_date_token(token: str) -> tuple[int, int | None, int | None] | None:
    match = _PLAIN_DATE_RE.fullmatch(token)
    if match is None:
        return None
    year = int(match.group("year"))
    month_text = match.group("month")
    day_text = match.group("day")
    month = int(month_text) if month_text is not None else None
    day = int(day_text) if day_text is not None else None
    try:
        _validate_date_components(year, month, day)
    except ValidationError:
        return None
    return year, month, day


def _precision_for(month: int | None, day: int | None) -> FuzzyDatePrecision:
    if day is not None:
        return FuzzyDatePrecision.DAY
    if month is not None:
        return FuzzyDatePrecision.MONTH
    return FuzzyDatePrecision.YEAR


@dataclass(frozen=True, slots=True)
class FuzzyDate:
    """A genealogical date that tolerates unknown or imprecise input."""

    raw: str
    qualifier: FuzzyDateQualifier
    precision: FuzzyDatePrecision
    year: int | None
    month: int | None
    day: int | None
    end_year: int | None = None
    end_month: int | None = None
    end_day: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "raw", _normalize_raw(self.raw))
        _validate_date_components(self.year, self.month, self.day)
        if self.end_year is not None and self.year is None:
            raise ValidationError("FuzzyDate end_year requires start year")
        if self.end_month is not None and self.end_year is None:
            raise ValidationError("FuzzyDate end_month requires end_year")
        if self.end_day is not None and self.end_month is None:
            raise ValidationError("FuzzyDate end_day requires end_month")
        _validate_date_components(self.end_year, self.end_month, self.end_day)

    @classmethod
    def parse(cls, raw: str) -> FuzzyDate:
        """Parse a fuzzy date string; unrecognized input degrades to UNKNOWN."""
        normalized = _normalize_raw(raw)

        prefix_match = _PREFIXED_DATE_RE.fullmatch(normalized)
        if prefix_match is not None:
            parsed = _parse_date_token(prefix_match.group("date"))
            if parsed is None:
                return cls._unknown(normalized)
            year, month, day = parsed
            prefix = prefix_match.group("prefix").upper()
            return cls(
                raw=normalized,
                qualifier=_PREFIX_QUALIFIERS[prefix],
                precision=_precision_for(month, day),
                year=year,
                month=month,
                day=day,
            )

        between_match = _BETWEEN_DATE_RE.fullmatch(normalized)
        if between_match is not None:
            start = _parse_date_token(between_match.group("start"))
            end = _parse_date_token(between_match.group("end"))
            if start is None or end is None:
                return cls._unknown(normalized)
            start_comparable = (start[0], start[1] or 0, start[2] or 0)
            end_comparable = (end[0], end[1] or 0, end[2] or 0)
            if end_comparable < start_comparable:
                return cls._unknown(normalized)
            year, month, day = start
            end_year, end_month, end_day = end
            return cls(
                raw=normalized,
                qualifier=FuzzyDateQualifier.BETWEEN,
                precision=_precision_for(month, day),
                year=year,
                month=month,
                day=day,
                end_year=end_year,
                end_month=end_month,
                end_day=end_day,
            )

        plain = _parse_date_token(normalized)
        if plain is not None:
            year, month, day = plain
            return cls(
                raw=normalized,
                qualifier=FuzzyDateQualifier.EXACT,
                precision=_precision_for(month, day),
                year=year,
                month=month,
                day=day,
            )

        return cls._unknown(normalized)

    @classmethod
    def try_parse(cls, raw: str) -> FuzzyDate | None:
        """Parse a fuzzy date, returning None when raw itself is invalid."""
        try:
            return cls.parse(raw)
        except ValidationError:
            return None

    @classmethod
    def _unknown(cls, raw: str) -> FuzzyDate:
        return cls(
            raw=raw,
            qualifier=FuzzyDateQualifier.UNKNOWN,
            precision=FuzzyDatePrecision.UNKNOWN,
            year=None,
            month=None,
            day=None,
        )

    def as_tuple(self) -> tuple[int | None, int | None, int | None]:
        """Return the start (year, month, day) components."""
        return self.year, self.month, self.day

    def comparable_start(self) -> tuple[int, int, int] | None:
        """Comparable start key; unknown components are represented as zero."""
        if self.year is None:
            return None
        return self.year, self.month or 0, self.day or 0
