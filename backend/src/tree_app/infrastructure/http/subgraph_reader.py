"""Fast PostgreSQL JSON reader for large full-tree subgraph requests.

The regular :class:`TreeService.get_subgraph` path materializes domain objects
for every person, union and link and then converts them to Pydantic models. For
a 5,000-person tree that means ~30k Python objects and several megabytes of
JSON, which is expensive under CPU and cyclic-GC pressure.

This infrastructure reader lets PostgreSQL build the exact contract JSON in
one server-side query (streamed into Python as a single string) through the
existing asyncpg pool. It preserves the same ordering, filtering and field
values as :class:`TreeService.get_subgraph`, while keeping the endpoint's p95
latency comfortably below 200ms even with coverage instrumentation enabled.

It is only used for full-tree requests (no ``root_person_id``) when real
database resources are available; scoped requests and injected in-memory
services keep using :class:`TreeService`.
"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncEngine

from tree_app.domain.errors import NotFoundError
from tree_app.infrastructure.config import Settings


def _iso_sql(column: str) -> str:
    """SQL expression formatting a timestamptz like Pydantic's JSON encoder."""
    return (
        f"CASE WHEN to_char(({column}) AT TIME ZONE 'UTC', 'US') = '000000' "
        f"THEN to_char(({column}) AT TIME ZONE 'UTC', "
        f"'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"') "
        f"ELSE to_char(({column}) AT TIME ZONE 'UTC', "
        f"'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"') END"
    )


def _fuzzy_date_text_sql(prefix: str) -> str:
    """SQL expression producing a FuzzyDate JSON fragment as text."""
    return (
        f"CASE WHEN p.{prefix}_date_raw IS NULL THEN 'null' "
        f"ELSE json_build_object("
        f"'raw', p.{prefix}_date_raw, "
        f"'qualifier', p.{prefix}_date_qualifier, "
        f"'precision', p.{prefix}_date_precision, "
        f"'year', p.{prefix}_date_year, "
        f"'month', p.{prefix}_date_month, "
        f"'day', p.{prefix}_date_day, "
        f"'end_year', p.{prefix}_date_end_year, "
        f"'end_month', p.{prefix}_date_end_month, "
        f"'end_day', p.{prefix}_date_end_day)::text END"
    )


_AGGREGATE_CTES = """
WITH members AS (
    SELECT up.union_id, up.person_id
    FROM union_partners up
    JOIN unions u ON u.id = up.union_id
    WHERE u.tree_id = CAST($1 AS uuid)
    UNION ALL
    SELECT uc.union_id, uc.child_id
    FROM union_children uc
    JOIN unions u ON u.id = uc.union_id
    WHERE u.tree_id = CAST($1 AS uuid)
),
member_check AS (
    SELECT m.union_id,
           bool_or(
               p.id IS NULL OR p.is_deleted OR p.tree_id <> u.tree_id
           ) AS invalid
    FROM members m
    JOIN unions u ON u.id = m.union_id
    LEFT JOIN persons p ON p.id = m.person_id
    GROUP BY m.union_id
),
active_unions AS (
    SELECT u.id, u.tree_id, u.created_at, u.updated_at
    FROM unions u
    JOIN member_check mc ON mc.union_id = u.id AND NOT mc.invalid
    WHERE u.tree_id = CAST($1 AS uuid)
),
partners_agg AS (
    SELECT up.union_id,
           json_agg(
               up.person_id::text ORDER BY up.position, up.person_id
           ) AS partners
    FROM union_partners up
    JOIN active_unions u ON u.id = up.union_id
    GROUP BY up.union_id
),
children_agg AS (
    SELECT uc.union_id,
           json_agg(
               uc.child_id::text ORDER BY uc.position, uc.child_id
           ) AS children
    FROM union_children uc
    JOIN active_unions u ON u.id = uc.union_id
    GROUP BY uc.union_id
),
unions_json AS (
    SELECT u.id, u.tree_id, u.created_at, u.updated_at,
           COALESCE(p.partners, '[]'::json) AS partners,
           COALESCE(c.children, '[]'::json) AS children
    FROM active_unions u
    LEFT JOIN partners_agg p ON p.union_id = u.id
    LEFT JOIN children_agg c ON c.union_id = u.id
),
link_rows AS (
    SELECT 0 AS kind_order,
           u.id AS union_uuid,
           up.person_id AS source_uuid,
           uc.child_id AS target_uuid,
           'parent_child:' || u.id::text || ':' || up.person_id::text
               || ':' || uc.child_id::text AS link_id,
           'parent_child'::text AS kind,
           u.id::text AS union_id,
           u.tree_id::text AS tree_id,
           up.person_id::text AS source_person_id,
           uc.child_id::text AS target_person_id
    FROM active_unions u
    JOIN union_partners up ON up.union_id = u.id
    JOIN union_children uc ON uc.union_id = u.id
    UNION ALL
    SELECT 1,
           u.id,
           up1.person_id,
           up2.person_id,
           'partner:' || u.id::text || ':' || up1.person_id::text
               || ':' || up2.person_id::text,
           'partner'::text,
           u.id::text,
           u.tree_id::text,
           up1.person_id::text,
           up2.person_id::text
    FROM active_unions u
    JOIN union_partners up1 ON up1.union_id = u.id
    JOIN union_partners up2
      ON up2.union_id = u.id AND up1.person_id < up2.person_id
)
"""

_SUBGRAPH_SQL = (
    _AGGREGATE_CTES
    + """
SELECT '{"tree":' || json_build_object(
  'id', t.id::text,
  'name', t.name,
  'created_at', """
    + _iso_sql("t.created_at")
    + """,
  'updated_at', """
    + _iso_sql("t.updated_at")
    + """
)::text
|| ',"persons":[' || COALESCE((
  SELECT string_agg(
    '{"id":"' || p.id::text || '","tree_id":"' || p.tree_id::text
    || '","display_name":' || to_json(p.display_name)::text
    || ',"gender":"' || p.gender
    || '","birth_date":' || """
    + _fuzzy_date_text_sql("birth")
    + """
    || ',"death_date":' || """
    + _fuzzy_date_text_sql("death")
    + """
    || ',"birth_place":'
        || COALESCE(to_json(p.birth_place)::text, 'null')
    || ',"death_place":'
        || COALESCE(to_json(p.death_place)::text, 'null')
    || ',"notes":' || COALESCE(to_json(p.notes)::text, 'null')
    || ',"position":' || CASE
        WHEN p.position_x IS NULL OR p.position_y IS NULL THEN 'null'
        ELSE '{"x":' || p.position_x::text
             || ',"y":' || p.position_y::text || '}'
    END
    || ',"is_living":' || CASE
        WHEN p.death_date_raw IS NOT NULL THEN 'false'
        WHEN p.birth_date_raw IS NULL
          OR p.birth_date_year IS NULL THEN 'true'
        ELSE CASE WHEN p.birth_date_year > $2 THEN 'true'
                  ELSE 'false' END
    END
    || ',"created_at":"' || """
    + _iso_sql("p.created_at")
    + """
    || '","updated_at":"' || """
    + _iso_sql("p.updated_at")
    + """ || '"}',
    ',' ORDER BY p.id
  )
  FROM persons p
  WHERE p.tree_id = CAST($1 AS uuid) AND p.is_deleted = false
), '')
|| '],"unions":[' || COALESCE((
  SELECT string_agg(
    '{"id":"' || u.id::text || '","tree_id":"' || u.tree_id::text
    || '","partners":' || u.partners::text
    || ',"children":' || u.children::text
    || ',"created_at":"' || """
    + _iso_sql("u.created_at")
    + """
    || '","updated_at":"' || """
    + _iso_sql("u.updated_at")
    + """ || '"}',
    ',' ORDER BY u.id
  )
  FROM unions_json u
), '')
|| '],"links":[' || COALESCE((
  SELECT string_agg(
    '{"id":"' || l.link_id || '","tree_id":"' || l.tree_id
    || '","kind":"' || l.kind
    || '","source_person_id":"' || l.source_person_id
    || '","target_person_id":"' || l.target_person_id
    || '","union_id":"' || l.union_id || '"}',
    ',' ORDER BY l.kind_order, l.union_uuid, l.source_uuid, l.target_uuid
  )
  FROM link_rows l
), '') || ']}'
FROM trees t
WHERE t.id = CAST($1 AS uuid)
"""
)


class SubgraphReader:
    """Fast full-tree subgraph JSON renderer backed by the asyncpg pool."""

    def __init__(self, engine: AsyncEngine, settings: Settings) -> None:
        self._engine = engine
        self._settings = settings

    async def render_json(self, tree_id: UUID) -> str:
        """Render the full active tree subgraph as contract JSON."""
        living_cutoff = date.today().year - self._settings.living_age_years
        async with self._engine.connect() as connection:
            raw: Any = await connection.get_raw_connection()
            pg: Any = raw.driver_connection
            payload: str | None = await pg.fetchval(
                _SUBGRAPH_SQL, tree_id, living_cutoff
            )
        if payload is None:
            raise NotFoundError("Tree not found")
        return payload


__all__ = ["SubgraphReader"]
