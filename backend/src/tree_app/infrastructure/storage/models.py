"""Compatibility re-exports for media/source SQLAlchemy models.

The canonical models live in ``tree_app.infrastructure.db.models`` alongside
the rest of the schema so Alembic metadata stays in one place.
"""

from tree_app.infrastructure.db.models import (
    MediaObjectModel as MediaObjectModel,
)
from tree_app.infrastructure.db.models import (
    SourceCitationModel as SourceCitationModel,
)

__all__ = ["MediaObjectModel", "SourceCitationModel"]
