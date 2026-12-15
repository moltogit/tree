"""Opaque share-token generation using a CSPRNG."""

from __future__ import annotations

import secrets

TOKEN_BYTES = 32


def generate_share_token() -> str:
    """Return a URL-safe opaque token with 256 bits of entropy.

    ``secrets.token_urlsafe(32)`` yields 43 URL-safe characters (>= 40) and
    is generated from the operating system CSPRNG, making collisions
    negligible.
    """
    return secrets.token_urlsafe(TOKEN_BYTES)
