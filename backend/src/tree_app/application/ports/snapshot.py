"""Port for creating pre-mutation snapshots."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from tree_app.domain.versioning import Snapshot


class SnapshotPort(Protocol):
    """Minimal snapshot capability required by reversible use cases."""

    async def create_snapshot(
        self,
        tree_id: UUID,
        *,
        label: str | None = None,
        reason: str | None = None,
    ) -> Snapshot: ...
