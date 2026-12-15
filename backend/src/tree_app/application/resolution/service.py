"""Application service orchestrating semantic duplicate resolution and merges."""

from __future__ import annotations

from uuid import UUID

from tree_app.application.dto import (
    MergeCandidateResult,
    MergePersonsResult,
    SubgraphView,
)
from tree_app.application.ports.snapshot import SnapshotPort
from tree_app.application.ports.vector import VectorStorePort
from tree_app.application.services.graph_service import TreeService
from tree_app.domain.entities.person import Person
from tree_app.domain.errors import TreeMismatchError, ValidationError
from tree_app.domain.resolution.chain import (
    DEFAULT_BLOCKING_THRESHOLD,
    ResolutionChain,
    iter_candidate_pairs,
)
from tree_app.domain.resolution.merge import plan_person_merge

DEFAULT_THRESHOLD = 0.75
DEFAULT_LIMIT = 20
MAX_LIMIT = 100
MERGE_SNAPSHOT_LABEL = "Antes de fusionar personas"
MERGE_SNAPSHOT_REASON = "merge_persons"


class ResolutionService:
    """List duplicate candidates and perform reversible person merges."""

    def __init__(
        self,
        tree_service: TreeService,
        snapshot_service: SnapshotPort,
        vector_store: VectorStorePort,
        *,
        chain: ResolutionChain | None = None,
        blocking_threshold: int = DEFAULT_BLOCKING_THRESHOLD,
    ) -> None:
        self._tree_service = tree_service
        self._snapshot_service = snapshot_service
        self._vector_store = vector_store
        self._chain = chain if chain is not None else ResolutionChain()
        self._blocking_threshold = blocking_threshold

    @staticmethod
    def _validate_threshold(threshold: float) -> float:
        if not 0.0 <= threshold <= 1.0:
            raise ValidationError("threshold must be between 0 and 1")
        return threshold

    @staticmethod
    def _validate_limit(limit: int) -> int:
        if not 1 <= limit <= MAX_LIMIT:
            raise ValidationError(f"limit must be between 1 and {MAX_LIMIT}")
        return limit

    async def list_candidates(
        self,
        tree_id: UUID,
        threshold: float = DEFAULT_THRESHOLD,
        limit: int = DEFAULT_LIMIT,
    ) -> list[MergeCandidateResult]:
        """Return explainable duplicate candidates ordered by score."""
        self._validate_threshold(threshold)
        self._validate_limit(limit)
        await self._tree_service.get_tree(tree_id)
        view = await self._tree_service.get_subgraph(tree_id)
        embeddings = await self._vector_store.list_document_embeddings(tree_id)

        candidates: list[MergeCandidateResult] = []
        for person_a, person_b in iter_candidate_pairs(
            view.persons, blocking_threshold=self._blocking_threshold
        ):
            evaluation = self._chain.evaluate(
                person_a,
                person_b,
                embeddings.get(person_a.id),
                embeddings.get(person_b.id),
            )
            if (
                evaluation.score <= 0.0
                or evaluation.score < threshold
                or not evaluation.reasons
            ):
                continue
            first, second = sorted((person_a, person_b), key=lambda p: str(p.id))
            candidates.append(
                MergeCandidateResult(
                    candidate_id=f"{first.id}:{second.id}",
                    score=round(evaluation.score, 4),
                    reasons=list(evaluation.reasons),
                    confidence=evaluation.confidence,
                    person_a=first,
                    person_b=second,
                )
            )

        candidates.sort(key=lambda item: (-item.score, item.candidate_id))
        return candidates[:limit]

    async def _require_pair(
        self, tree_id: UUID, primary_person_id: UUID, secondary_person_id: UUID
    ) -> tuple[SubgraphView, Person, Person]:
        await self._tree_service.get_tree(tree_id)
        if primary_person_id == secondary_person_id:
            raise ValidationError(
                "Cannot merge a person with themselves", code="same_person"
            )
        primary = await self._tree_service.get_person(primary_person_id)
        secondary = await self._tree_service.get_person(secondary_person_id)
        if primary.tree_id != tree_id or secondary.tree_id != tree_id:
            raise TreeMismatchError("Persons must belong to the same tree")
        view = await self._tree_service.get_subgraph(tree_id)
        return view, primary, secondary

    async def merge_persons(
        self,
        tree_id: UUID,
        primary_person_id: UUID,
        secondary_person_id: UUID,
        *,
        dry_run: bool = False,
    ) -> MergePersonsResult:
        """Fusionar dos personas de forma atómica, reversible y opcionalmente dry-run."""
        view, primary, secondary = await self._require_pair(
            tree_id, primary_person_id, secondary_person_id
        )

        if dry_run:
            plan = plan_person_merge(primary, secondary, view.unions)
            return MergePersonsResult(
                primary_person=plan.primary,
                secondary_person_id=secondary.id,
                snapshot_id=None,
                undo_token=None,
                moved_links=plan.moved_links,
                dry_run=True,
            )

        # The snapshot commits before the merge transaction and acts as a safety
        # net. A snapshot failure aborts the merge (exception propagates).
        snapshot = await self._snapshot_service.create_snapshot(
            tree_id,
            reason=MERGE_SNAPSHOT_REASON,
            label=MERGE_SNAPSHOT_LABEL,
        )
        outcome = await self._tree_service.merge_persons(
            tree_id, primary_person_id, secondary_person_id
        )
        return MergePersonsResult(
            primary_person=outcome.primary_person,
            secondary_person_id=outcome.secondary_person_id,
            snapshot_id=snapshot.id,
            undo_token=outcome.undo_token,
            moved_links=outcome.moved_links,
            dry_run=False,
        )
