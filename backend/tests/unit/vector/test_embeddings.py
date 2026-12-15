"""Unit tests for deterministic hash embeddings."""

from __future__ import annotations

import math

import pytest

from tree_app.application.ports.embedding import EmbeddingPort
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.vector.embeddings import (
    DeterministicHashEmbedding,
    build_embedding_provider,
)


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


async def test_embed_shape_and_unit_norm() -> None:
    provider = DeterministicHashEmbedding(dim=64)
    vector = await provider.embed_query("Familia García en Rosario")
    assert len(vector) == 64
    assert all(isinstance(value, float) for value in vector)
    norm = math.sqrt(sum(value * value for value in vector))
    assert math.isclose(norm, 1.0, rel_tol=1e-9, abs_tol=1e-9)


async def test_embedding_is_deterministic_across_instances() -> None:
    first = DeterministicHashEmbedding(dim=128)
    second = DeterministicHashEmbedding(dim=128)
    texts = ["Ana María nació en 1940", "Beto trabajó en Córdoba"]
    assert await first.embed(texts) == await second.embed(texts)
    assert await first.embed_query(texts[0]) == await first.embed_query(texts[0])
    assert await first.embed_query(texts[0]) == (await first.embed(texts))[0]


async def test_embedding_normalizes_accents_and_case() -> None:
    provider = DeterministicHashEmbedding(dim=64)
    accented = await provider.embed_query("José Ángel")
    plain = await provider.embed_query("jose angel")
    assert accented == plain


async def test_batch_preserves_order_and_returns_one_vector_per_text() -> None:
    provider = DeterministicHashEmbedding(dim=32)
    texts = ["uno", "dos", "tres"]
    batch = await provider.embed(texts)
    assert len(batch) == len(texts)
    singles = [await provider.embed_query(text) for text in texts]
    assert batch == singles
    assert await provider.embed([]) == []


async def test_shared_tokens_are_more_similar_than_unrelated_texts() -> None:
    provider = DeterministicHashEmbedding(dim=384)
    base = await provider.embed_query("familia garcia buenos aires nacimiento")
    related = await provider.embed_query("familia garcia cordoba matrimonio")
    unrelated = await provider.embed_query("satelite orbital telescopio astrofisica")
    assert _cosine(base, related) > _cosine(base, unrelated)


async def test_empty_or_punctuation_only_text_yields_nonzero_vector() -> None:
    provider = DeterministicHashEmbedding(dim=16)
    for text in ("", "   ", "!!! ..."):
        vector = await provider.embed_query(text)
        assert len(vector) == 16
        assert any(component != 0.0 for component in vector)
        norm = math.sqrt(sum(value * value for value in vector))
        assert math.isclose(norm, 1.0, rel_tol=1e-9, abs_tol=1e-9)


def test_invalid_dimension_and_factory() -> None:
    with pytest.raises(ValueError):
        DeterministicHashEmbedding(dim=0)

    settings = Settings(_env_file=None, embedding_dim=24)
    provider = build_embedding_provider(settings)
    assert isinstance(provider, DeterministicHashEmbedding)
    assert provider.dim == 24
    assert isinstance(provider, EmbeddingPort)
