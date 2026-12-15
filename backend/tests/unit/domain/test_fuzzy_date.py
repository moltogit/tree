import pytest

from tree_app.domain import (
    FuzzyDate,
    FuzzyDatePrecision,
    FuzzyDateQualifier,
    ValidationError,
)


def test_parse_exact_formats() -> None:
    year = FuzzyDate.parse("1900")
    assert year == FuzzyDate(
        raw="1900",
        qualifier=FuzzyDateQualifier.EXACT,
        precision=FuzzyDatePrecision.YEAR,
        year=1900,
        month=None,
        day=None,
    )
    month = FuzzyDate.parse("1900-05")
    assert (month.qualifier, month.precision) == (
        FuzzyDateQualifier.EXACT,
        FuzzyDatePrecision.MONTH,
    )
    assert (month.year, month.month, month.day) == (1900, 5, None)
    day = FuzzyDate.parse("1900-05-12")
    assert (day.qualifier, day.precision) == (
        FuzzyDateQualifier.EXACT,
        FuzzyDatePrecision.DAY,
    )
    assert (day.year, day.month, day.day) == (1900, 5, 12)
    assert day.as_tuple() == (1900, 5, 12)
    assert day.comparable_start() == (1900, 5, 12)
    assert month.comparable_start() == (1900, 5, 0)
    assert year.comparable_start() == (1900, 0, 0)


def test_parse_tolerates_single_digit_month_day() -> None:
    parsed = FuzzyDate.parse("1900-5-3")
    assert (parsed.year, parsed.month, parsed.day) == (1900, 5, 3)
    assert parsed.precision is FuzzyDatePrecision.DAY


@pytest.mark.parametrize(
    ("raw", "qualifier"),
    [
        ("ABT 1900", FuzzyDateQualifier.ABOUT),
        ("abt 1900-05", FuzzyDateQualifier.ABOUT),
        ("Abt 1900-05-12", FuzzyDateQualifier.ABOUT),
        ("BEF 1950", FuzzyDateQualifier.BEFORE),
        ("bef 1900-05", FuzzyDateQualifier.BEFORE),
        ("AFT 1900", FuzzyDateQualifier.AFTER),
        ("aft 1900-05-12", FuzzyDateQualifier.AFTER),
    ],
)
def test_parse_qualified_dates(raw: str, qualifier: FuzzyDateQualifier) -> None:
    parsed = FuzzyDate.parse(raw)
    assert parsed.qualifier is qualifier
    assert parsed.year is not None
    assert parsed.precision is not FuzzyDatePrecision.UNKNOWN


def test_parse_between_and_normalizes_spaces() -> None:
    parsed = FuzzyDate.parse("  bet   1900-05-12   and   1910-06-01  ")
    assert parsed.raw == "bet 1900-05-12 and 1910-06-01"
    assert parsed.qualifier is FuzzyDateQualifier.BETWEEN
    assert parsed.precision is FuzzyDatePrecision.DAY
    assert parsed.as_tuple() == (1900, 5, 12)
    assert (parsed.end_year, parsed.end_month, parsed.end_day) == (1910, 6, 1)


def test_parse_between_years() -> None:
    parsed = FuzzyDate.parse("BET 1900 AND 1910")
    assert parsed.qualifier is FuzzyDateQualifier.BETWEEN
    assert parsed.precision is FuzzyDatePrecision.YEAR
    assert (parsed.year, parsed.end_year) == (1900, 1910)
    assert parsed.end_month is None
    assert parsed.end_day is None


@pytest.mark.parametrize(
    "raw",
    [
        "circa 1900",
        "1900-13",
        "1900-00",
        "1900-02-30",
        "1900-01-32",
        "ABT 1900-13",
        "BEF 1900-02-30",
        "BET 1900-13 AND 1910",
        "BET 1900 AND 1910-13",
        "BET 1910 AND 1900",
        "0000-01-01",
    ],
)
def test_parse_unrecognized_or_invalid_degrades_to_unknown(raw: str) -> None:
    parsed = FuzzyDate.parse(raw)
    assert parsed.raw == raw
    assert parsed.qualifier is FuzzyDateQualifier.UNKNOWN
    assert parsed.precision is FuzzyDatePrecision.UNKNOWN
    assert parsed.as_tuple() == (None, None, None)
    assert parsed.end_year is None
    assert parsed.comparable_start() is None


def test_parse_empty_and_too_long_raise() -> None:
    with pytest.raises(ValidationError):
        FuzzyDate.parse("")
    with pytest.raises(ValidationError):
        FuzzyDate.parse("   ")
    with pytest.raises(ValidationError):
        FuzzyDate.parse("x" * 121)
    assert FuzzyDate.parse("x" * 120).qualifier is FuzzyDateQualifier.UNKNOWN
    assert FuzzyDate.parse("  " + "x" * 120 + "  ").raw == "x" * 120


def test_try_parse() -> None:
    assert FuzzyDate.try_parse("") is None
    assert FuzzyDate.try_parse("   ") is None
    assert FuzzyDate.try_parse("nonsense") is not None
    assert FuzzyDate.try_parse("1900").year == 1900


def test_direct_construction_validation() -> None:
    valid = FuzzyDate(
        raw="  ABT   1900  ",
        qualifier=FuzzyDateQualifier.ABOUT,
        precision=FuzzyDatePrecision.YEAR,
        year=1900,
        month=None,
        day=None,
    )
    assert valid.raw == "ABT 1900"
    assert valid.comparable_start() == (1900, 0, 0)

    with pytest.raises(ValidationError):
        FuzzyDate(
            raw="",
            qualifier=FuzzyDateQualifier.UNKNOWN,
            precision=FuzzyDatePrecision.UNKNOWN,
            year=None,
            month=None,
            day=None,
        )
    cases: list[dict[str, object]] = [
        {"month": 13},
        {"month": 0},
        {"day": 32},
        {"month": 5, "day": 32},
        {"year": None, "month": 5},
        {"day": 5},
        {"year": None, "end_year": 1910},
        {"end_month": 6},
        {"end_day": 6},
        {"year": 1900, "month": 2, "day": 30},
        {"year": 0, "month": 1, "day": 1},
        {
            "year": 1900,
            "month": 5,
            "day": 12,
            "end_year": 1910,
            "end_month": 13,
            "end_day": None,
        },
    ]
    for kwargs in cases:
        params: dict[str, object] = {
            "raw": "1900",
            "qualifier": FuzzyDateQualifier.EXACT,
            "precision": FuzzyDatePrecision.YEAR,
            "year": 1900,
            "month": None,
            "day": None,
        }
        params.update(kwargs)
        with pytest.raises(ValidationError):
            FuzzyDate(**params)  # type: ignore[arg-type]


def test_fuzzy_date_is_frozen_and_hashable() -> None:
    parsed = FuzzyDate.parse("1900")
    assert hash(parsed) == hash(FuzzyDate.parse("1900"))
    with pytest.raises(AttributeError):
        parsed.raw = "changed"  # type: ignore[misc]
