"""Readiness use case: runs dependency checks and aggregates their state."""

import asyncio
from collections.abc import Iterable
from dataclasses import dataclass

import structlog

from tree_app.application.ports.readiness import ReadinessChecker
from tree_app.domain.value_objects.readiness import CheckState, ReadinessState

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class ReadinessReport:
    """Aggregated readiness result."""

    status: ReadinessState
    checks: dict[str, CheckState]


class ReadinessService:
    """Aggregates one or more checkers into a readiness report."""

    def __init__(self, checkers: Iterable[ReadinessChecker]) -> None:
        self._checkers: tuple[ReadinessChecker, ...] = tuple(checkers)

    async def check(self) -> ReadinessReport:
        results = await asyncio.gather(
            *(self._run_checker(checker) for checker in self._checkers)
        )
        checks = {
            checker.name: state
            for checker, state in zip(self._checkers, results, strict=True)
        }
        degraded = any(state is CheckState.ERROR for state in checks.values())
        status = ReadinessState.DEGRADED if degraded else ReadinessState.READY
        return ReadinessReport(status=status, checks=checks)

    async def _run_checker(self, checker: ReadinessChecker) -> CheckState:
        try:
            return await checker.check()
        except Exception:
            logger.exception("readiness_check_failed", checker=checker.name)
            return CheckState.ERROR
