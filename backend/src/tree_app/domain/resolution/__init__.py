"""Pure semantic entity-resolution domain (normalization and chains)."""

from tree_app.domain.resolution.chain import (
    DateCompatibilityHandler,
    EmbeddingSimilarityHandler,
    NameSimilarityHandler,
    ResolutionChain,
    ResolutionContext,
    ResolutionEvaluation,
    ResolutionHandler,
    blocking_key,
    cosine_similarity,
    iter_candidate_pairs,
    name_similarity,
)
from tree_app.domain.resolution.merge import MergePlan, plan_person_merge
from tree_app.domain.resolution.normalization import (
    is_placeholder_name,
    normalize_name,
    normalize_text_for_embedding,
    phonetic_key,
    tokenize_name,
)

__all__ = [
    "DateCompatibilityHandler",
    "EmbeddingSimilarityHandler",
    "MergePlan",
    "NameSimilarityHandler",
    "ResolutionChain",
    "ResolutionContext",
    "ResolutionEvaluation",
    "ResolutionHandler",
    "blocking_key",
    "cosine_similarity",
    "is_placeholder_name",
    "iter_candidate_pairs",
    "name_similarity",
    "normalize_name",
    "normalize_text_for_embedding",
    "phonetic_key",
    "plan_person_merge",
    "tokenize_name",
]
