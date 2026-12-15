"""Readiness checker port."""

from typing import Protocol, runtime_checkable

from tree_app.domain.value_objects.readiness import CheckState


@runtime_checkable
class ReadinessChecker(Protocol):
    """Port for a single dependency health check."""

    name: str

    async def check(self) -> CheckState:
        """Return the current state of the dependency without raising."""
        ...
