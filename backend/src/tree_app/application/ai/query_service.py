"""Graph-RAG streaming query service (hybrid vector + graph retrieval)."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from uuid import UUID

from tree_app.application.ai.narrative import build_person_context
from tree_app.application.dto import SubgraphView
from tree_app.application.ports.embedding import EmbeddingPort
from tree_app.application.ports.llm import (
    ChatMessage,
    LLMPort,
    LLMUnavailableError,
)
from tree_app.application.ports.vector import VectorSearchResult, VectorStorePort
from tree_app.application.services.graph_service import TreeService
from tree_app.domain.entities.person import Person
from tree_app.domain.errors import NotFoundError, ValidationError

MAX_QUESTION_LENGTH = 1000
SEARCH_LIMIT = 6
MAX_CONTEXT_PERSONS = 8
MAX_NEIGHBOR_SEEDS = 4
MAX_FALLBACK_CITATIONS = 3

SYSTEM_PROMPT = (
    "Respondé solo con el contexto del árbol; si no alcanza decí que no hay "
    "información; citá siempre usando [person_id / source_id] tal como figura "
    "en el contexto; no inventes datos."
)

_CITATION_RE = re.compile(
    r"\[([0-9a-fA-F-]{36})\s*/\s*([0-9a-fA-F-]{36}|-)\]"
)


@dataclass(frozen=True, slots=True)
class AiCitation:
    """A person/source citation emitted after the answer completes."""

    person_id: UUID | None
    source_id: UUID | None
    label: str

    def to_dict(self) -> dict[str, object]:
        return {
            "person_id": str(self.person_id) if self.person_id is not None else None,
            "source_id": str(self.source_id) if self.source_id is not None else None,
            "label": self.label,
        }


@dataclass(frozen=True, slots=True)
class AiQueryEvent:
    """Named SSE event payload."""

    event: str
    data: dict[str, object]


@dataclass(frozen=True, slots=True)
class _ContextEntry:
    person_id: UUID
    source_id: UUID | None
    label: str
    content: str

    @property
    def marker(self) -> str:
        source = str(self.source_id) if self.source_id is not None else "-"
        return f"[{self.person_id} / {source}]"

    def block(self) -> str:
        return f"- {self.marker} {self.content}"


def _flatten_content(content: str) -> str:
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    return " | ".join(lines)


class AiQueryService:
    """Answer natural-language questions over a tree with strict citations."""

    def __init__(
        self,
        tree_service: TreeService,
        vector_store: VectorStorePort,
        embedding_provider: EmbeddingPort,
        llm_provider: LLMPort,
        settings: object,
    ) -> None:
        self._tree_service = tree_service
        self._vector_store = vector_store
        self._embedding_provider = embedding_provider
        self._llm_provider = llm_provider
        self._settings = settings

    @staticmethod
    def _validate_question(question: str) -> str:
        if not isinstance(question, str):
            raise ValidationError("Question must be a string")
        cleaned = question.strip()
        if not cleaned:
            raise ValidationError("Question must not be empty")
        if len(question) > MAX_QUESTION_LENGTH:
            raise ValidationError(
                f"Question must be at most {MAX_QUESTION_LENGTH} characters"
            )
        return cleaned

    async def _validate_focus(self, tree_id: UUID, person_id: UUID) -> None:
        person = await self._tree_service.get_person(person_id)
        if person.tree_id != tree_id:
            raise NotFoundError("Person not found in tree")

    async def validate_query(
        self,
        tree_id: UUID,
        question: str,
        person_id: UUID | None = None,
    ) -> None:
        """Validate pre-stream inputs so route errors map to ProblemDetails."""
        self._validate_question(question)
        await self._tree_service.get_tree(tree_id)
        if person_id is not None:
            await self._validate_focus(tree_id, person_id)

    def _build_entries(
        self,
        subgraph: SubgraphView,
        hits: Sequence[VectorSearchResult],
        focus_person_id: UUID | None,
    ) -> list[_ContextEntry]:
        persons_by_id: dict[UUID, Person] = {
            person.id: person for person in subgraph.persons
        }
        ordered: list[UUID] = []

        def add(person_id: UUID) -> None:
            if person_id in persons_by_id and person_id not in ordered:
                ordered.append(person_id)

        if focus_person_id is not None:
            add(focus_person_id)

        hits_by_person: dict[UUID, VectorSearchResult] = {}
        for hit in hits:
            if hit.person_id not in persons_by_id:
                continue
            if hit.person_id not in hits_by_person:
                hits_by_person[hit.person_id] = hit
            add(hit.person_id)

        adjacency: dict[UUID, set[UUID]] = {}
        for link in subgraph.links:
            source = link.source_person_id
            target = link.target_person_id
            if source not in persons_by_id or target not in persons_by_id:
                continue
            if source == target:
                continue
            adjacency.setdefault(source, set()).add(target)
            adjacency.setdefault(target, set()).add(source)

        seeds = list(ordered[:MAX_NEIGHBOR_SEEDS])
        for seed in seeds:
            for neighbor in sorted(adjacency.get(seed, set()), key=str):
                if len(ordered) >= MAX_CONTEXT_PERSONS:
                    break
                add(neighbor)
            if len(ordered) >= MAX_CONTEXT_PERSONS:
                break

        entries: list[_ContextEntry] = []
        for person_id in ordered[:MAX_CONTEXT_PERSONS]:
            person = persons_by_id[person_id]
            matched_hit = hits_by_person.get(person_id)
            if matched_hit is not None and person_id != focus_person_id:
                content = _flatten_content(matched_hit.content)
            else:
                narrative, _ = build_person_context(subgraph, person)
                content = _flatten_content(narrative)
            if not content:
                content = f"Nombre: {person.display_name}"
            entries.append(
                _ContextEntry(
                    person_id=person_id,
                    source_id=None,
                    label=person.display_name,
                    content=content,
                )
            )
        return entries

    @staticmethod
    def _build_messages(
        question: str, entries: Sequence[_ContextEntry]
    ) -> list[ChatMessage]:
        context_lines = "\n".join(entry.block() for entry in entries)
        user_content = f"Pregunta: {question}\n\nContexto:\n{context_lines}"
        return [
            ChatMessage(role="system", content=SYSTEM_PROMPT),
            ChatMessage(role="user", content=user_content),
        ]

    @staticmethod
    def _extract_citations(
        answer: str,
        entries: Sequence[_ContextEntry],
        subgraph: SubgraphView,
    ) -> list[AiCitation]:
        persons_by_id = {person.id: person for person in subgraph.persons}
        seen: set[tuple[UUID | None, UUID | None]] = set()
        citations: list[AiCitation] = []

        for match in _CITATION_RE.finditer(answer):
            try:
                person_id = UUID(match.group(1))
            except ValueError:
                continue
            source_raw = match.group(2)
            source_id: UUID | None = None
            if source_raw != "-":
                try:
                    source_id = UUID(source_raw)
                except ValueError:
                    continue
            key = (person_id, source_id)
            if key in seen:
                continue
            seen.add(key)
            person = persons_by_id.get(person_id)
            label = person.display_name if person is not None else "Persona"
            citations.append(
                AiCitation(
                    person_id=person_id,
                    source_id=source_id,
                    label=label,
                )
            )

        if not citations and entries:
            for entry in entries[:MAX_FALLBACK_CITATIONS]:
                key = (entry.person_id, entry.source_id)
                if key in seen:
                    continue
                seen.add(key)
                citations.append(
                    AiCitation(
                        person_id=entry.person_id,
                        source_id=entry.source_id,
                        label=entry.label,
                    )
                )
        return citations

    async def stream_query(
        self,
        tree_id: UUID,
        question: str,
        person_id: UUID | None = None,
    ) -> AsyncIterator[tuple[str, dict[str, object]]]:
        """Yield ``(event_name, payload)`` pairs for token/citation/done/error."""
        cleaned_question = self._validate_question(question)
        await self._tree_service.get_tree(tree_id)
        if person_id is not None:
            await self._validate_focus(tree_id, person_id)

        try:
            query_embedding = await self._embedding_provider.embed_query(
                cleaned_question
            )
            raw_hits = await self._vector_store.search_similar(
                tree_id,
                query_embedding,
                limit=SEARCH_LIMIT,
                min_score=0.0,
            )
            hits = [hit for hit in raw_hits if hit.score > 0.0]
            subgraph = await self._tree_service.get_subgraph(tree_id)
            entries = self._build_entries(subgraph, hits, person_id)
            messages = self._build_messages(cleaned_question, entries)

            chunks: list[str] = []
            async for chunk in self._llm_provider.stream(messages):
                if not chunk:
                    continue
                chunks.append(chunk)
                yield ("token", {"text": chunk})
            answer = "".join(chunks)
            citations = self._extract_citations(answer, entries, subgraph)
            for citation in citations:
                yield ("citation", citation.to_dict())
            yield (
                "done",
                {
                    "answer": answer,
                    "citations": [citation.to_dict() for citation in citations],
                },
            )
        except Exception as exc:
            detail = str(exc) or "La consulta al árbol falló"
            yield ("error", {"detail": detail})

    async def collect_stream(
        self,
        tree_id: UUID,
        question: str,
        person_id: UUID | None = None,
    ) -> tuple[str, list[AiCitation]]:
        """Convenience collector for non-streaming callers and unit tests."""
        answer = ""
        citations: list[AiCitation] = []
        async for event, data in self.stream_query(
            tree_id, question, person_id=person_id
        ):
            if event == "token":
                answer += str(data.get("text", ""))
            elif event == "error":
                detail = str(data.get("detail") or "La consulta al árbol falló")
                raise LLMUnavailableError(detail)
            elif event == "done":
                raw_answer = data.get("answer")
                if isinstance(raw_answer, str):
                    answer = raw_answer
                raw_citations = data.get("citations")
                if isinstance(raw_citations, list):
                    citations = []
                    for item in raw_citations:
                        if not isinstance(item, dict):
                            continue
                        raw_person = item.get("person_id")
                        raw_source = item.get("source_id")
                        raw_label = item.get("label")
                        if not isinstance(raw_label, str):
                            continue
                        citations.append(
                            AiCitation(
                                person_id=(
                                    UUID(raw_person)
                                    if isinstance(raw_person, str)
                                    else None
                                ),
                                source_id=(
                                    UUID(raw_source)
                                    if isinstance(raw_source, str)
                                    else None
                                ),
                                label=raw_label,
                            )
                        )
        return answer, citations

    async def answer(
        self,
        tree_id: UUID,
        question: str,
        person_id: UUID | None = None,
    ) -> str:
        """Return just the complete answer text."""
        answer, _ = await self.collect_stream(
            tree_id, question, person_id=person_id
        )
        return answer
