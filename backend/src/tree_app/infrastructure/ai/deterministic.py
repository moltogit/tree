"""Deterministic, offline fake LLM for local development, CI and tests.

The fake understands the small context format built by ``AiQueryService``::

    Contexto:
    - [<person_id> / <source_id|->] Nombre: ... | Notas: ...

It answers in Spanish from the first context blocks and repeats their exact
citation markers so the Graph-RAG extraction pipeline can be tested without
any network access.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Sequence

from tree_app.application.ports.llm import ChatMessage

_NO_CONTEXT_ANSWER = "No encontré información en el árbol para esa pregunta."
_CONTEXT_LINE_RE = re.compile(
    r"^-\s*\[([0-9a-fA-F-]{36})\s*/\s*([0-9a-fA-F-]{36}|-)\]\s*(.*)$"
)
_CHUNK_SIZE = 24
_MAX_SUMMARY_CHARS = 240
_TOTAL_PERSONS_RE = re.compile(r"personas_activas=(\d+)")
_COUNT_QUESTION_RE = re.compile(
    r"\b(cu[aá]nt[oa]s?|n[uú]mero|total)\b.*\b(personas?|miembros?|familiares?|individuos?)\b"
)


def _parse_context_section(text: str) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    for raw_line in text.splitlines():
        match = _CONTEXT_LINE_RE.match(raw_line.strip())
        if match is None:
            continue
        person_id, source_id, content = match.groups()
        marker = f"[{person_id} / {source_id}]"
        entries.append((marker, content.strip()))
    return entries


def _extract_contexts(messages: Sequence[ChatMessage]) -> list[tuple[str, str]]:
    for message in reversed(messages):
        marker_index = message.content.find("Contexto:")
        if marker_index == -1:
            continue
        section = message.content[marker_index + len("Contexto:") :]
        return _parse_context_section(section)

    for message in reversed(messages):
        entries = _parse_context_section(message.content)
        if entries:
            return entries
    return []


class DeterministicFakeLLM:
    """Offline LLMPort implementation with strict, deterministic citations."""

    @staticmethod
    def _question_from(messages: Sequence[ChatMessage]) -> str:
        for message in reversed(messages):
            if message.role != "user":
                continue
            marker = message.content.find("Pregunta:")
            if marker == -1:
                continue
            line = message.content[marker + len("Pregunta:") :].splitlines()
            if line:
                return line[0].strip()
        return ""

    @staticmethod
    def _total_persons(messages: Sequence[ChatMessage]) -> int | None:
        for message in reversed(messages):
            match = _TOTAL_PERSONS_RE.search(message.content)
            if match is not None:
                return int(match.group(1))
        return None

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> str:
        del temperature, max_tokens
        question = self._question_from(messages)
        total_persons = self._total_persons(messages)
        if total_persons is not None and _COUNT_QUESTION_RE.search(question.lower()):
            noun = "persona activa" if total_persons == 1 else "personas activas"
            return f"El árbol tiene {total_persons} {noun}."
        entries = _extract_contexts(messages)
        if not entries:
            return _NO_CONTEXT_ANSWER
        summaries: list[str] = []
        for marker, content in entries[:2]:
            summary = content.strip()
            if len(summary) > _MAX_SUMMARY_CHARS:
                summary = summary[: _MAX_SUMMARY_CHARS - 3].rstrip() + "..."
            summaries.append(f"{marker} {summary}")
        if len(summaries) == 1:
            return f"Según la información del árbol: {summaries[0]}"
        body = "\n".join(f"- {summary}" for summary in summaries)
        return f"Según la información del árbol:\n{body}"

    async def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        text = await self.generate(
            messages, temperature=temperature, max_tokens=max_tokens
        )
        for start in range(0, len(text), _CHUNK_SIZE):
            yield text[start : start + _CHUNK_SIZE]
