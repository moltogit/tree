"""Name normalization and a deterministic Spanish phonetic key.

Both helpers are pure and framework-free. They intentionally favour
determinism and explainability over linguistic completeness: duplicate
resolution must produce the same score in every process and every language
runtime, and each transformation is documented so reviewers can reason about
false positives/negatives.

``phonetic_key`` implements a small Soundex-like algorithm tuned for Spanish:

* accents are removed and text is case-folded;
* ``CH`` stays a digraph; ``H`` is dropped elsewhere;
* ``B``/``V`` and ``W`` collapse to ``B``;
* ``C``/``K``/``Q`` collapse to ``K`` (``X`` becomes ``KS``);
* ``S``/``Z`` collapse to ``S``;
* ``G``/``J`` collapse to ``J``;
* ``LL`` collapses to ``Y`` (plain ``Y`` is kept);
* any run of the same letter collapses to one letter.

So ``Pérez``/``Perez`` -> ``peres``, ``Baca``/``Vaca`` -> ``baka`` and
``Llano``/``Yano`` -> ``yano``.
"""

from __future__ import annotations

import re
import unicodedata

_SPACE_RE = re.compile(r"\s+")

#: Names that carry no identifying signal and must never drive a merge.
PLACEHOLDER_NAMES = frozenset(
    {
        "",
        "sin nombre",
        "desconocido",
        "desconocida",
        "unknown",
        "nn",
    }
)


def _strip_accents(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value)
    return "".join(
        character
        for character in decomposed
        if unicodedata.category(character) != "Mn"
    )


def normalize_name(text: str) -> str:
    """Lowercase, accent-strip, punctuate-strip and collapse ``text``."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    lowered = _strip_accents(text).casefold()
    pieces: list[str] = []
    for character in lowered:
        if character.isalnum():
            pieces.append(character)
        elif character.isspace() or unicodedata.category(character)[0] in {"P", "S"}:
            pieces.append(" ")
        else:
            # Control/format characters carry no name information.
            pieces.append(" ")
    return _SPACE_RE.sub(" ", "".join(pieces)).strip()


def normalize_text_for_embedding(text: str) -> str:
    """Canonical text used before hashing/embedding comparisons.

    Identical to :func:`normalize_name` for prose, kept as a separate public
    name so callers can document their intent.
    """
    return normalize_name(text)


def tokenize_name(text: str) -> list[str]:
    """Normalize a name and return its non-empty tokens."""
    normalized = normalize_name(text)
    if not normalized:
        return []
    return normalized.split(" ")


def is_placeholder_name(text: str) -> bool:
    """Whether a name is a known placeholder without identifying signal."""
    return normalize_name(text) in PLACEHOLDER_NAMES


def phonetic_key(word: str) -> str:
    """Return the deterministic Spanish phonetic key for one word."""
    if not isinstance(word, str):
        raise TypeError("word must be a string")
    letters = [
        character
        for character in _strip_accents(word).casefold()
        if character.isalnum() and not character.isdigit()
    ]
    if not letters:
        return ""

    mapped: list[str] = []
    index = 0
    while index < len(letters):
        character = letters[index]
        following = letters[index + 1] if index + 1 < len(letters) else ""

        if character == "h":
            index += 1
            continue
        if character == "c" and following == "h":
            mapped.append("ch")
            index += 2
            continue
        if character == "l" and following == "l":
            mapped.append("y")
            index += 2
            continue
        if character in {"b", "v", "w"}:
            mapped.append("b")
        elif character in {"c", "k", "q"}:
            mapped.append("k")
        elif character in {"s", "z"}:
            mapped.append("s")
        elif character in {"g", "j"}:
            mapped.append("j")
        elif character == "x":
            mapped.append("ks")
        elif character.isalnum():
            mapped.append(character)
        index += 1

    collapsed: list[str] = []
    for character in mapped:
        if not collapsed or collapsed[-1] != character:
            collapsed.append(character)
    return "".join(collapsed)[:24]
