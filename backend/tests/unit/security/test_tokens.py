"""Unit tests for opaque share-token generation."""

from __future__ import annotations

import re

from tree_app.infrastructure.auth.tokens import TOKEN_BYTES, generate_share_token

_URL_SAFE = re.compile(r"^[A-Za-z0-9_-]+$")


def test_generate_share_token_has_url_safe_high_entropy_format() -> None:
    token = generate_share_token()
    assert len(token) >= 40
    assert len(token) <= 128
    assert _URL_SAFE.match(token)
    assert TOKEN_BYTES == 32


def test_generate_share_token_is_unique() -> None:
    tokens = {generate_share_token() for _ in range(200)}
    assert len(tokens) == 200
