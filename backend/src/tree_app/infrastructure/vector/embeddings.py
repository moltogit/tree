"""Deterministic, dependency-free hash embeddings for local/CI RAG indexing."""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections.abc import Sequence

from tree_app.application.ports.embedding import EmbeddingPort
from tree_app.infrastructure.config import Settings

_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


def _normalize_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    without_accents = "".join(
        character
        for character in decomposed
        if unicodedata.category(character) != "Mn"
    )
    return without_accents.lower()


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(_normalize_text(text))


class DeterministicHashEmbedding:
    """Hash tokens into a fixed-dimensional signed bag-of-words vector.

    The same text always yields the exact same vector across processes. Texts
    sharing tokens have higher cosine similarity than unrelated texts.
    """

    def __init__(self, dim: int = 384) -> None:
        if dim < 1:
            raise ValueError("embedding dim must be positive")
        self.dim = dim

    def _embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        normalized = _normalize_text(text)
        tokens = _TOKEN_RE.findall(normalized)
        if tokens:
            for token in tokens:
                digest = hashlib.sha256(token.encode("utf-8")).digest()
                index = int.from_bytes(digest[:4], "big") % self.dim
                sign = 1.0 if digest[4] & 1 else -1.0
                vector[index] += sign
        else:
            basis = normalized if normalized else text
            digest = hashlib.sha256(basis.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[index] = sign

        norm = math.sqrt(sum(component * component for component in vector))
        if norm == 0.0:
            digest = hashlib.sha256(text.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vector = [0.0] * self.dim
            vector[index] = sign
            norm = 1.0
        return [component / norm for component in vector]

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._embed_one(text)


def build_embedding_provider(settings: Settings) -> EmbeddingPort:
    """Build the configured embedding provider through the AI factory."""
    from tree_app.infrastructure.ai.factory import (
        build_embedding_provider as factory_build_embedding_provider,
    )

    return factory_build_embedding_provider(settings)
