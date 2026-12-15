import math
from dataclasses import FrozenInstanceError

import pytest

from tree_app.domain import DEFAULT_DISPLAY_NAME, Gender, Point, ValidationError


def test_gender_values() -> None:
    assert [gender.value for gender in Gender] == ["unknown", "male", "female", "other"]
    assert Gender.UNKNOWN == "unknown"


def test_default_display_name() -> None:
    assert DEFAULT_DISPLAY_NAME == "Sin nombre"


def test_point_valid_and_coerces_to_float() -> None:
    point = Point(x=1, y=2.5)
    assert point.x == 1.0
    assert point.y == 2.5
    assert isinstance(point.x, float)
    with pytest.raises(FrozenInstanceError):
        point.x = 3.0  # type: ignore[misc]


@pytest.mark.parametrize(
    ("x", "y"),
    [
        (math.nan, 0.0),
        (0.0, math.nan),
        (math.inf, 0.0),
        (0.0, -math.inf),
    ],
)
def test_point_rejects_non_finite(x: float, y: float) -> None:
    with pytest.raises(ValidationError):
        Point(x=x, y=y)
