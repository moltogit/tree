"""Pure chain-of-responsibility for semantic duplicate resolution.

The chain evaluates a pair of :class:`~tree_app.domain.entities.person.Person`
entities and combines independent evidence handlers:

* ``NameSimilarityHandler`` (weight ``0.55``)
* ``DateCompatibilityHandler`` (weight ``0.25``)
* ``EmbeddingSimilarityHandler`` (weight ``0.20``)

Score formula
-------------

For every *informative* handler (one that has the data needed to decide)::

    score = sum(weight_i * score_i) / sum(weight_i)

Weights are renormalized over informative handlers so a person without a RAG
document is not penalized for missing embeddings. Handlers that lack data are
neutral (the date handler still reports ``0.45`` internally) and excluded from
the denominator.

Guards keep the result explainable:

* a conflicting birth/death year is blocking and forces ``score = 0.0``;
* placeholder names (``Sin nombre``...) are not informative;
* if names are clearly different (``name_score < 0.40``) the final score is
  capped at ``0.49``, so dates or embeddings can never merge different people;
* confidence is ``high`` at ``>= 0.90``, ``medium`` at ``>= 0.80`` and ``low``
  otherwise (blocked pairs are always ``low``).

Pairs are canonicalized by person id before evaluation, which makes
``evaluate(a, b) == evaluate(b, a)`` exact (including reason ordering).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import combinations
from math import sqrt
from typing import Protocol
from uuid import UUID

from tree_app.domain.entities.person import Person
from tree_app.domain.errors import ValidationError
from tree_app.domain.resolution.normalization import (
    is_placeholder_name,
    normalize_name,
    phonetic_key,
    tokenize_name,
)
from tree_app.domain.value_objects.fuzzy_date import FuzzyDate, FuzzyDatePrecision

NAME_WEIGHT = 0.55
DATE_WEIGHT = 0.25
EMBEDDING_WEIGHT = 0.20

NAME_REASON_THRESHOLD = 0.55
EMBEDDING_REASON_THRESHOLD = 0.55
NEUTRAL_DATE_SCORE = 0.45
NAME_MISMATCH_CAP = 0.49
NAME_MISMATCH_SCORE = 0.40
DEFAULT_BLOCKING_THRESHOLD = 500


@dataclass(frozen=True, slots=True)
class ResolutionContext:
    """Immutable input shared by all handlers."""

    persons: Mapping[UUID, Person]
    embeddings_by_person_id: Mapping[UUID, Sequence[float]] | None = None


@dataclass(frozen=True, slots=True)
class ResolutionEvaluation:
    """Final explainable score for one candidate pair."""

    score: float
    reasons: list[str]
    confidence: str


@dataclass(frozen=True, slots=True)
class HandlerEvaluation:
    """One handler's contribution before weights are applied."""

    score: float
    reasons: tuple[str, ...] = ()
    informative: bool = True
    blocking: bool = False


class ResolutionHandler(Protocol):
    """A single link of the resolution chain."""

    name: str
    weight: float

    def evaluate(
        self,
        context: ResolutionContext,
        person_a: Person,
        person_b: Person,
    ) -> HandlerEvaluation: ...


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def _ratio(left: str, right: str) -> float:
    return SequenceMatcher(None, left, right, autojunk=False).ratio()


def name_similarity(name_a: str, name_b: str) -> float:
    """Score two display names in ``[0, 1]`` using normalized and phonetic data."""
    normalized_a = normalize_name(name_a)
    normalized_b = normalize_name(name_b)
    if is_placeholder_name(normalized_a) or is_placeholder_name(normalized_b):
        return 0.0
    if normalized_a == normalized_b:
        return 1.0

    tokens_a = tokenize_name(normalized_a)
    tokens_b = tokenize_name(normalized_b)
    char_ratio = _ratio(normalized_a, normalized_b)
    sorted_ratio = _ratio(" ".join(sorted(tokens_a)), " ".join(sorted(tokens_b)))

    set_a = set(tokens_a)
    set_b = set(tokens_b)
    union = set_a | set_b
    token_score = len(set_a & set_b) / len(union) if union else 0.0

    phonemes_a = [phonetic_key(token) for token in tokens_a]
    phonemes_b = [phonetic_key(token) for token in tokens_b]
    phonetic_equal = bool(phonemes_a) and sorted(phonemes_a) == sorted(phonemes_b)
    phonetic_score = (
        1.0
        if phonetic_equal
        else _ratio(" ".join(phonemes_a), " ".join(phonemes_b))
    )

    score = (
        0.40 * max(char_ratio, sorted_ratio)
        + 0.35 * token_score
        + 0.25 * phonetic_score
    )
    if phonetic_equal:
        score += 0.08
    return _clamp(score)


class NameSimilarityHandler:
    """Name evidence: character, token-set and phonetic agreement."""

    name = "name_similarity"
    weight = NAME_WEIGHT

    def evaluate(
        self,
        context: ResolutionContext,
        person_a: Person,
        person_b: Person,
    ) -> HandlerEvaluation:
        del context
        name_a = person_a.display_name
        name_b = person_b.display_name
        if is_placeholder_name(name_a) or is_placeholder_name(name_b):
            return HandlerEvaluation(score=0.0, informative=False)
        score = name_similarity(name_a, name_b)
        reasons: tuple[str, ...] = (
            (self.name,) if score >= NAME_REASON_THRESHOLD else ()
        )
        return HandlerEvaluation(score=score, reasons=reasons)


def _date_agreement(
    date_a: FuzzyDate | None,
    date_b: FuzzyDate | None,
    *,
    reason: str,
    conflict_reason: str,
) -> HandlerEvaluation:
    """Compare one date field returning score, informative flag and reasons."""
    if (
        date_a is None
        or date_b is None
        or date_a.year is None
        or date_b.year is None
    ):
        return HandlerEvaluation(score=NEUTRAL_DATE_SCORE, informative=False)

    if date_a.year != date_b.year:
        return HandlerEvaluation(
            score=0.0,
            reasons=(conflict_reason,),
            informative=True,
            blocking=True,
        )

    if date_a.raw == date_b.raw:
        return HandlerEvaluation(score=1.0, reasons=(reason,))

    if (
        date_a.month is not None
        and date_b.month is not None
        and date_a.day is not None
        and date_b.day is not None
    ):
        if (date_a.month, date_a.day) == (date_b.month, date_b.day):
            return HandlerEvaluation(score=1.0, reasons=(reason,))
        return HandlerEvaluation(score=0.60)

    if (
        date_a.month is not None
        and date_b.month is not None
        and date_a.month != date_b.month
    ):
        return HandlerEvaluation(score=0.70)

    if (
        date_a.precision is FuzzyDatePrecision.YEAR
        and date_b.precision is FuzzyDatePrecision.YEAR
    ):
        return HandlerEvaluation(score=0.90, reasons=(reason,))

    return HandlerEvaluation(score=0.90, reasons=(reason,))


class DateCompatibilityHandler:
    """Birth/death agreement; conflicting years veto the candidate."""

    name = "date_compatibility"
    weight = DATE_WEIGHT

    def evaluate(
        self,
        context: ResolutionContext,
        person_a: Person,
        person_b: Person,
    ) -> HandlerEvaluation:
        del context
        components = [
            _date_agreement(
                person_a.birth_date,
                person_b.birth_date,
                reason="same_birth_date",
                conflict_reason="conflicting_birth_date",
            ),
            _date_agreement(
                person_a.death_date,
                person_b.death_date,
                reason="same_death_date",
                conflict_reason="conflicting_death_date",
            ),
        ]
        blocking = [component for component in components if component.blocking]
        if blocking:
            reasons: list[str] = []
            for component in blocking:
                reasons.extend(component.reasons)
            return HandlerEvaluation(
                score=0.0,
                reasons=tuple(reasons),
                informative=True,
                blocking=True,
            )

        informative = [component for component in components if component.informative]
        if not informative:
            return HandlerEvaluation(score=NEUTRAL_DATE_SCORE, informative=False)

        score = sum(component.score for component in informative) / len(informative)
        reasons = []
        for component in informative:
            if component.score >= 0.90:
                reasons.extend(component.reasons)
        return HandlerEvaluation(score=score, reasons=tuple(reasons))


def cosine_similarity(
    vector_a: Sequence[float], vector_b: Sequence[float]
) -> float | None:
    """Cosine similarity clamped to ``[0, 1]``; ``None`` for unusable vectors."""
    if not vector_a or not vector_b or len(vector_a) != len(vector_b):
        return None
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for left, right in zip(vector_a, vector_b, strict=True):
        dot += float(left) * float(right)
        norm_a += float(left) * float(left)
        norm_b += float(right) * float(right)
    if norm_a <= 0.0 or norm_b <= 0.0:
        return None
    return _clamp(dot / (sqrt(norm_a) * sqrt(norm_b)))


class EmbeddingSimilarityHandler:
    """Already-loaded embedding agreement; never calls an external service."""

    name = "semantic_similarity"
    weight = EMBEDDING_WEIGHT

    def evaluate(
        self,
        context: ResolutionContext,
        person_a: Person,
        person_b: Person,
    ) -> HandlerEvaluation:
        vectors = context.embeddings_by_person_id or {}
        similarity = cosine_similarity(
            vectors.get(person_a.id, ()), vectors.get(person_b.id, ())
        )
        if similarity is None:
            return HandlerEvaluation(score=0.0, informative=False)
        reasons: tuple[str, ...] = (
            (self.name,) if similarity >= EMBEDDING_REASON_THRESHOLD else ()
        )
        return HandlerEvaluation(score=similarity, reasons=reasons)


class ResolutionChain:
    """Ordered handler chain producing weighted, explainable evaluations."""

    def __init__(
        self, handlers: Sequence[ResolutionHandler] | None = None
    ) -> None:
        self._handlers: tuple[ResolutionHandler, ...] = tuple(
            handlers
            if handlers is not None
            else (
                NameSimilarityHandler(),
                DateCompatibilityHandler(),
                EmbeddingSimilarityHandler(),
            )
        )

    @property
    def handlers(self) -> tuple[ResolutionHandler, ...]:
        """Handlers in evaluation order."""
        return self._handlers

    def evaluate(
        self,
        person_a: Person,
        person_b: Person,
        embeddings_a: Sequence[float] | None = None,
        embeddings_b: Sequence[float] | None = None,
    ) -> ResolutionEvaluation:
        """Evaluate a pair; the result is symmetric in its two persons."""
        if person_a.id == person_b.id:
            raise ValidationError(
                "A person cannot be a duplicate candidate of themselves",
                code="same_person",
            )

        first, second = person_a, person_b
        first_embedding, second_embedding = embeddings_a, embeddings_b
        if str(second.id) < str(first.id):
            first, second = second, first
            first_embedding, second_embedding = second_embedding, first_embedding

        embeddings: dict[UUID, Sequence[float]] = {}
        if first_embedding is not None:
            embeddings[first.id] = first_embedding
        if second_embedding is not None:
            embeddings[second.id] = second_embedding

        context = ResolutionContext(
            persons={first.id: first, second.id: second},
            embeddings_by_person_id=embeddings,
        )
        return self.evaluate_context(context, first.id, second.id)

    def evaluate_context(
        self,
        context: ResolutionContext,
        person_a_id: UUID,
        person_b_id: UUID,
    ) -> ResolutionEvaluation:
        """Evaluate two person ids already present in ``context``."""
        if person_a_id == person_b_id:
            raise ValidationError(
                "A person cannot be a duplicate candidate of themselves",
                code="same_person",
            )
        try:
            person_a = context.persons[person_a_id]
            person_b = context.persons[person_b_id]
        except KeyError as exc:
            raise ValidationError("Resolution context is missing a person") from exc

        if str(person_b.id) < str(person_a.id):
            person_a, person_b = person_b, person_a

        weighted_score = 0.0
        total_weight = 0.0
        reasons: list[str] = []
        blocking_reasons: list[str] = []
        name_evaluation: HandlerEvaluation | None = None

        for handler in self._handlers:
            evaluation = handler.evaluate(context, person_a, person_b)
            if handler.name == NameSimilarityHandler.name:
                name_evaluation = evaluation
            if evaluation.blocking:
                blocking_reasons.extend(evaluation.reasons)
                continue
            if not evaluation.informative:
                continue
            weighted_score += handler.weight * evaluation.score
            total_weight += handler.weight
            reasons.extend(evaluation.reasons)

        score = weighted_score / total_weight if total_weight > 0.0 else 0.0

        if name_evaluation is not None:
            if not name_evaluation.informative:
                score = min(score, NEUTRAL_DATE_SCORE)
            elif name_evaluation.score < NAME_MISMATCH_SCORE:
                score = min(score, NAME_MISMATCH_CAP)

        if blocking_reasons:
            score = 0.0
            reasons.extend(blocking_reasons)

        score = _clamp(score)
        if blocking_reasons:
            confidence = "low"
        elif score >= 0.90:
            confidence = "high"
        elif score >= 0.80:
            confidence = "medium"
        else:
            confidence = "low"

        deduped_reasons: list[str] = []
        for reason in reasons:
            if reason not in deduped_reasons:
                deduped_reasons.append(reason)
        return ResolutionEvaluation(
            score=score, reasons=deduped_reasons, confidence=confidence
        )


def blocking_key(person: Person) -> tuple[str, str]:
    """Cheap key used to avoid the full O(n^2) scan on large trees.

    Returns ``(phonetic_key(first_token), first_letter)``; two persons are only
    compared when they share at least one key. ``N < 500`` trees skip blocking
    entirely (they are small and exactness matters more than speed).
    """
    tokens = tokenize_name(person.display_name)
    if not tokens:
        return "", ""
    first = tokens[0]
    return phonetic_key(first), first[:1]


def iter_candidate_pairs(
    persons: Iterable[Person],
    *,
    blocking_threshold: int = DEFAULT_BLOCKING_THRESHOLD,
) -> list[tuple[Person, Person]]:
    """Return deterministic candidate pairs, blocking for large trees."""
    ordered = sorted(persons, key=lambda person: str(person.id))
    if len(ordered) <= blocking_threshold:
        return list(combinations(ordered, 2))

    buckets: dict[str, list[int]] = defaultdict(list)
    for index, person in enumerate(ordered):
        phonetic, initial = blocking_key(person)
        if phonetic:
            buckets[f"phonetic:{phonetic}"].append(index)
        if initial:
            buckets[f"initial:{initial}"].append(index)

    pair_indices: set[tuple[int, int]] = set()
    for indices in buckets.values():
        for left, right in combinations(indices, 2):
            pair_indices.add((left, right))
    return [(ordered[left], ordered[right]) for left, right in sorted(pair_indices)]
