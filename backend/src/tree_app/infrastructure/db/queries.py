"""PostgreSQL queries that are clearer as raw SQL, including recursive CTEs."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

_NEIGHBORHOOD_SQL = text(
    """
    WITH RECURSIVE
    member_edges(union_id, person_id) AS (
        SELECT up.union_id, up.person_id
        FROM union_partners up
        UNION
        SELECT uc.union_id, uc.child_id
        FROM union_children uc
    ),
    reachable(person_id, hops) AS (
        SELECT CAST(:root_person_id AS uuid), 0
        UNION
        SELECT m2.person_id, r.hops + 1
        FROM reachable r
        JOIN member_edges m1 ON m1.person_id = r.person_id
        JOIN unions u1
          ON u1.id = m1.union_id
         AND u1.tree_id = CAST(:tree_id AS uuid)
        JOIN member_edges m2 ON m2.union_id = m1.union_id
        JOIN unions u
          ON u.id = m2.union_id
         AND u.tree_id = CAST(:tree_id AS uuid)
        JOIN persons p
          ON p.id = m2.person_id
         AND p.tree_id = CAST(:tree_id AS uuid)
         AND p.is_deleted = false
        WHERE r.hops < :max_depth
    )
    SELECT DISTINCT person_id FROM reachable
    """
)


async def fetch_neighborhood_person_ids(
    session: AsyncSession,
    *,
    tree_id: UUID,
    root_person_id: UUID,
    depth: int,
) -> set[UUID]:
    """Return all person ids within ``depth`` union hops of the root person."""
    result = await session.execute(
        _NEIGHBORHOOD_SQL,
        {
            "tree_id": str(tree_id),
            "root_person_id": str(root_person_id),
            "max_depth": depth,
        },
    )
    identifiers: set[UUID] = set()
    for row in result:
        raw = row[0]
        identifiers.add(raw if isinstance(raw, UUID) else UUID(str(raw)))
    return identifiers


_PERSONS_COLUMNS = """
    id, tree_id, display_name, gender,
    birth_date_raw, birth_date_qualifier, birth_date_precision,
    birth_date_year, birth_date_month, birth_date_day,
    birth_date_end_year, birth_date_end_month, birth_date_end_day,
    death_date_raw, death_date_qualifier, death_date_precision,
    death_date_year, death_date_month, death_date_day,
    death_date_end_year, death_date_end_month, death_date_end_day,
    birth_place, death_place, notes, position_x, position_y,
    created_at, updated_at
"""

PERSONS_BY_TREE_SQL = text(
    f"""
    SELECT {_PERSONS_COLUMNS}
    FROM persons
    WHERE tree_id = CAST(:tree_id AS uuid)
      AND is_deleted = false
    ORDER BY created_at, id
    """
)

PERSONS_BY_TREE_WITH_DELETED_SQL = text(
    f"""
    SELECT {_PERSONS_COLUMNS}
    FROM persons
    WHERE tree_id = CAST(:tree_id AS uuid)
    ORDER BY created_at, id
    """
)

UNIONS_BY_TREE_SQL = text(
    """
    SELECT id, tree_id, created_at, updated_at
    FROM unions
    WHERE tree_id = CAST(:tree_id AS uuid)
    ORDER BY created_at, id
    """
)

UNION_PARTNERS_BY_TREE_SQL = text(
    """
    SELECT up.union_id, up.person_id
    FROM union_partners up
    JOIN unions u ON u.id = up.union_id
    WHERE u.tree_id = CAST(:tree_id AS uuid)
    ORDER BY up.union_id, up.position, up.person_id
    """
)

UNION_CHILDREN_BY_TREE_SQL = text(
    """
    SELECT uc.union_id, uc.child_id
    FROM union_children uc
    JOIN unions u ON u.id = uc.union_id
    WHERE u.tree_id = CAST(:tree_id AS uuid)
    ORDER BY uc.union_id, uc.position, uc.child_id
    """
)
