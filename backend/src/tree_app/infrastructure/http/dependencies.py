"""FastAPI dependencies for graph routes."""

from __future__ import annotations

from fastapi import Request

from tree_app.application.services.graph_service import TreeService
from tree_app.infrastructure.auth.service import ShareService
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.db.snapshots.service import SnapshotService


def get_tree_service(request: Request) -> TreeService:
    """Resolve the application TreeService from application state."""
    service: TreeService = request.app.state.tree_service
    return service


def get_share_service(request: Request) -> ShareService:
    """Resolve the application ShareService from application state."""
    service: ShareService = request.app.state.share_service
    return service


def get_snapshot_service(request: Request) -> SnapshotService:
    """Resolve the application SnapshotService from application state."""
    service: SnapshotService = request.app.state.snapshot_service
    return service


def get_settings(request: Request) -> Settings:
    """Resolve settings from application state."""
    settings: Settings = request.app.state.settings
    return settings
