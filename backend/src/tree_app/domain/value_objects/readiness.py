"""Readiness value objects shared across layers."""

from enum import StrEnum


class CheckState(StrEnum):
    """Result of a single readiness dependency check."""

    OK = "ok"
    SKIPPED = "skipped"
    ERROR = "error"


class ReadinessState(StrEnum):
    """Overall service readiness state."""

    READY = "ready"
    DEGRADED = "degraded"
