"""Person-related scalar value objects and display defaults."""

import math
from dataclasses import dataclass
from enum import StrEnum

from tree_app.domain.errors import ValidationError

DEFAULT_DISPLAY_NAME = "Sin nombre"


class Gender(StrEnum):
    """Gender values accepted by the v1 contract."""

    UNKNOWN = "unknown"
    MALE = "male"
    FEMALE = "female"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class Point:
    """Canvas position in logical coordinates."""

    x: float
    y: float

    def __post_init__(self) -> None:
        if not math.isfinite(self.x) or not math.isfinite(self.y):
            raise ValidationError("Point coordinates must be finite numbers")
        object.__setattr__(self, "x", float(self.x))
        object.__setattr__(self, "y", float(self.y))
