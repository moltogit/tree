"""Application service exposing kinship, timeline and origins analytics."""

from __future__ import annotations

from uuid import UUID

from tree_app.application.services.graph_service import TreeService
from tree_app.domain.analytics import (
    KinshipLink,
    KinshipResult,
    OriginsResult,
    TimelineEventResult,
    aggregate_origins,
    build_timeline,
    calculate_kinship,
)
from tree_app.domain.entities.person import Person
from tree_app.domain.errors import NotFoundError


class AnalyticsService:
    """Compute analytics from a tree's active subgraph."""

    def __init__(self, tree_service: TreeService) -> None:
        self._tree_service = tree_service

    async def _active_persons_and_links(
        self, tree_id: UUID
    ) -> tuple[dict[UUID, Person], list[KinshipLink]]:
        await self._tree_service.get_tree(tree_id)
        view = await self._tree_service.get_subgraph(tree_id)
        persons = {person.id: person for person in view.persons}
        links = [
            KinshipLink(
                source_id=link.source_person_id,
                target_id=link.target_person_id,
                kind=link.kind,
                link_id=link.id,
            )
            for link in sorted(view.links, key=lambda item: item.id)
        ]
        return persons, links

    async def get_kinship(
        self, tree_id: UUID, person_a_id: UUID, person_b_id: UUID
    ) -> KinshipResult:
        persons, links = await self._active_persons_and_links(tree_id)
        if person_a_id not in persons:
            raise NotFoundError("Person not found", code="person_not_found")
        if person_b_id not in persons:
            raise NotFoundError("Person not found", code="person_not_found")
        return calculate_kinship(person_a_id, person_b_id, persons, links)

    async def get_timeline(self, tree_id: UUID) -> list[TimelineEventResult]:
        persons, _ = await self._active_persons_and_links(tree_id)
        return build_timeline(persons.values())

    async def get_origins(self, tree_id: UUID) -> OriginsResult:
        persons, _ = await self._active_persons_and_links(tree_id)
        return aggregate_origins(persons.values())
