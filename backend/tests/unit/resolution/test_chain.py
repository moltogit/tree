"""Unit and property tests for the resolution chain."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tree_app.domain.entities.person import Person
from tree_app.domain.errors import ValidationError
from tree_app.domain.resolution.chain import (
    DateCompatibilityHandler,
    EmbeddingSimilarityHandler,
    NameSimilarityHandler,
    ResolutionChain,
    ResolutionContext,
    cosine_similarity,
    iter_candidate_pairs,
    name_similarity,
)
from tree_app.domain.value_objects.fuzzy_date import FuzzyDate

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def person(
    name: str,
    *,
    person_id: UUID | None = None,
    tree_id: UUID | None = None,
    birth: str | None = None,
    death: str | None = None,
    notes: str | None = None,
) -> Person:
    return Person(
        id=person_id if person_id is not None else uuid4(),
        tree_id=tree_id if tree_id is not None else uuid4(),
        display_name=name,
        birth_date=FuzzyDate.parse(birth) if birth is not None else None,
        death_date=FuzzyDate.parse(death) if death is not None else None,
        notes=notes,
        created_at=NOW,
        updated_at=NOW,
    )


def test_name_similarity_handles_accents_and_unrelated_names() -> None:
    assert name_similarity("José Pérez", "Jose Perez") == 1.0
    assert name_similarity("Pérez, José", "José Pérez") >= 0.90
    assert name_similarity("Ana", "María") < 0.50
    assert name_similarity("Pérez", "Peres") >= 0.60
    assert name_similarity("Sin nombre", "Sin nombre") == 0.0


def test_chain_prefers_name_and_date_evidence() -> None:
    chain = ResolutionChain()
    jose = person("José Pérez", birth="1950-05-10", death="2000")
    duplicate = person("Jose Perez", birth="1950-05-10", death="2000")
    evaluation = chain.evaluate(jose, duplicate)
    assert evaluation.score >= 0.90
    assert evaluation.confidence == "high"
    assert evaluation.reasons == ["name_similarity", "same_birth_date", "same_death_date"]


def test_chain_uses_embeddings_and_reports_semantic_reason() -> None:
    chain = ResolutionChain()
    jose = person("José Pérez", birth="1950")
    duplicate = person("Jose Perez", birth="1950")
    evaluation = chain.evaluate(jose, duplicate, [1.0, 0.0], [0.9, 0.1])
    assert "semantic_similarity" in evaluation.reasons
    assert evaluation.confidence == "high"


def test_chain_missing_embedding_is_neutral() -> None:
    chain = ResolutionChain()
    jose = person("José Pérez")
    duplicate = person("Jose Perez")
    evaluation = chain.evaluate(jose, duplicate)
    assert evaluation.score == pytest.approx(1.0)
    assert "semantic_similarity" not in evaluation.reasons


def test_chain_conflicting_dates_veto_the_pair() -> None:
    chain = ResolutionChain()
    jose = person("José Pérez", birth="1950-05-10")
    other = person("Jose Perez", birth="1980-05-10")
    evaluation = chain.evaluate(jose, other)
    assert evaluation.score == 0.0
    assert evaluation.confidence == "low"
    assert "conflicting_birth_date" in evaluation.reasons


def test_very_different_names_never_merge_on_dates_or_embeddings() -> None:
    chain = ResolutionChain()
    ana = person("Ana", birth="1950")
    maria = person("María", birth="1950")
    evaluation = chain.evaluate(ana, maria, [1.0, 0.0], [1.0, 0.0])
    assert evaluation.score < 0.50
    assert evaluation.confidence == "low"


def test_placeholder_names_do_not_produce_high_scores() -> None:
    chain = ResolutionChain()
    first = person("Sin nombre", birth="1950")
    second = person("Sin nombre", birth="1950")
    evaluation = chain.evaluate(first, second)
    assert evaluation.score <= 0.45
    assert evaluation.confidence == "low"


def test_dates_unknown_are_neutral_and_year_precision_scores_nine() -> None:
    handler = DateCompatibilityHandler()
    first = person("Ana")
    second = person("Ana")
    unknown = handler.evaluate(
        ResolutionContext(persons={first.id: first, second.id: second}), first, second
    )
    assert unknown.informative is False
    assert unknown.score == pytest.approx(0.45)
    assert unknown.reasons == ()

    year_first = person("Ana", birth="1950")
    year_second = person("Ana", birth="ABT 1950")
    year = handler.evaluate(
        ResolutionContext(persons={year_first.id: year_first, year_second.id: year_second}),
        year_first,
        year_second,
    )
    assert year.score == pytest.approx(0.90)
    assert year.reasons == ("same_birth_date",)


def test_embedding_handler_and_cosine_parity() -> None:
    assert cosine_similarity([1.0, 0.0], [0.5, 0.8660254]) == pytest.approx(0.5, abs=1e-5)
    assert cosine_similarity([0.0, 0.0], [1.0, 0.0]) is None
    assert cosine_similarity([1.0, 0.0], [1.0]) is None
    assert cosine_similarity([], []) is None
    assert cosine_similarity([-1.0, 0.0], [1.0, 0.0]) == 0.0

    handler = EmbeddingSimilarityHandler()
    first = person("Ana")
    second = person("Ana")
    context = ResolutionContext(
        persons={first.id: first, second.id: second},
        embeddings_by_person_id={first.id: [1.0, 0.0], second.id: [1.0, 0.0]},
    )
    evaluation = handler.evaluate(context, first, second)
    assert evaluation.score == pytest.approx(1.0)
    assert evaluation.reasons == ("semantic_similarity",)


def test_handlers_expose_documented_weights() -> None:
    assert NameSimilarityHandler.weight == 0.55
    assert DateCompatibilityHandler.weight == 0.25
    assert EmbeddingSimilarityHandler.weight == 0.20
    assert [handler.name for handler in ResolutionChain().handlers] == [
        "name_similarity",
        "date_compatibility",
        "semantic_similarity",
    ]


def test_evaluate_is_symmetric_and_rejects_self_pairs() -> None:
    chain = ResolutionChain()
    jose = person("José Pérez", birth="1950-05-10")
    duplicate = person("Jose Perez", birth="1950-05-10")
    first = chain.evaluate(jose, duplicate, [1.0, 0.0], [0.9, 0.1])
    second = chain.evaluate(duplicate, jose, [0.9, 0.1], [1.0, 0.0])
    assert first == second
    with pytest.raises(ValidationError) as exc_info:
        chain.evaluate(jose, jose)
    assert exc_info.value.code == "same_person"


def test_evaluate_context_requires_both_persons() -> None:
    chain = ResolutionChain()
    jose = person("José")
    with pytest.raises(ValidationError):
        chain.evaluate_context(
            ResolutionContext(persons={jose.id: jose}),
            jose.id,
            uuid4(),
        )
    with pytest.raises(ValidationError):
        chain.evaluate_context(
            ResolutionContext(persons={jose.id: jose}), jose.id, jose.id
        )


def test_blocking_avoids_unrelated_pairs_on_large_inputs() -> None:
    jose = person("José")
    duplicate = person("Jose")
    ana = person("Ana")
    pairs = iter_candidate_pairs([jose, duplicate, ana], blocking_threshold=1)
    assert len(pairs) == 1
    assert {person.id for person in pairs[0]} == {jose.id, duplicate.id}

    all_pairs = iter_candidate_pairs([jose, duplicate, ana], blocking_threshold=10)
    assert len(all_pairs) == 3


@st.composite
def _person_pair(draw: st.DrawFn) -> tuple[Person, Person]:
    alphabet = st.characters(min_codepoint=65, max_codepoint=122, blacklist_categories=("Cs",))
    names = st.text(alphabet=alphabet, min_size=0, max_size=24)
    left = draw(names).strip() or "X"
    right = draw(names).strip() or "Y"
    return person(left), person(right)


@given(_person_pair())
def test_property_scores_stay_in_range_and_are_symmetric(
    pair: tuple[Person, Person],
) -> None:
    chain = ResolutionChain()
    first, second = pair
    evaluation = chain.evaluate(first, second)
    reverse = chain.evaluate(second, first)
    assert 0.0 <= evaluation.score <= 1.0
    assert evaluation == reverse
    assert evaluation.confidence in {"high", "medium", "low"}


@given(st.lists(st.floats(min_value=-1, max_value=1), min_size=2, max_size=2))
def test_property_cosine_is_always_clamped(vector: list[float]) -> None:
    value = cosine_similarity(vector, vector)
    if value is not None:
        assert 0.0 <= value <= 1.0


def test_custom_handler_sequence_is_preserved() -> None:
    handler = NameSimilarityHandler()
    chain = ResolutionChain([handler])
    assert chain.handlers == (handler,)


def test_embedding_sequence_type_is_accepted() -> None:
    chain = ResolutionChain()
    first = person("Ana")
    second = person("Ana")
    vector: Sequence[float] = [1.0, 0.0]
    evaluation = chain.evaluate(first, second, vector, vector)
    assert "semantic_similarity" in evaluation.reasons
