"""Graph-RAG streaming query service (hybrid vector + graph retrieval)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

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

_WORD_RE = re.compile(r"[a-z0-9]+")

_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "al",
        "algo",
        "arbol",
        "as",
        "como",
        "con",
        "cual",
        "cuales",
        "cuando",
        "cuanta",
        "cuantas",
        "cuanto",
        "cuantos",
        "de",
        "del",
        "dato",
        "datos",
        "decime",
        "dime",
        "donde",
        "el",
        "en",
        "e",
        "era",
        "eran",
        "es",
        "esa",
        "ese",
        "eso",
        "esta",
        "este",
        "familia",
        "familiar",
        "familiares",
        "fue",
        "fueron",
        "hay",
        "informacion",
        "la",
        "las",
        "le",
        "les",
        "lo",
        "los",
        "mas",
        "me",
        "mi",
        "mis",
        "o",
        "os",
        "para",
        "por",
        "porque",
        "persona",
        "personas",
        "pregunta",
        "que",
        "quien",
        "quienes",
        "sabes",
        "se",
        "sin",
        "sobre",
        "son",
        "su",
        "sus",
        "te",
        "total",
        "tu",
        "tus",
        "u",
        "un",
        "una",
        "unas",
        "unos",
        "y",
        "yo",
    }
)

_RELATION_SYNONYMS: dict[str, str] = {
    "padre": "parent",
    "padres": "parent",
    "madre": "parent",
    "madres": "parent",
    "papa": "parent",
    "mama": "parent",
    "progenitor": "parent",
    "progenitores": "parent",
    "hijo": "child",
    "hijos": "child",
    "hija": "child",
    "hijas": "child",
    "abuelo": "grandparent",
    "abuelos": "grandparent",
    "abuela": "grandparent",
    "abuelas": "grandparent",
    "nieto": "grandchild",
    "nietos": "grandchild",
    "nieta": "grandchild",
    "nietas": "grandchild",
    "pareja": "partner",
    "parejas": "partner",
    "esposo": "partner",
    "esposos": "partner",
    "esposa": "partner",
    "esposas": "partner",
    "marido": "partner",
    "mujer": "partner",
    "conyuge": "partner",
    "hermano": "sibling",
    "hermanos": "sibling",
    "hermana": "sibling",
    "hermanas": "sibling",
    "tio": "uncle",
    "tios": "uncle",
    "tia": "uncle",
    "tias": "uncle",
    "primo": "cousin",
    "primos": "cousin",
    "prima": "cousin",
    "primas": "cousin",
}
_RELATION_KINDS: frozenset[str] = frozenset(
    {"parent", "child", "grandparent", "grandchild", "partner", "sibling", "uncle", "cousin"}
)
_COUNT_QUESTION_RE = re.compile(
    r"\b(cuant[oa]s?|numero|total)\b.*\b(personas?|miembros?|familiares?|individuos?)\b"
)
_MIN_CANDIDATE_SCORE = 0.001


def _normalize_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.lower())
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _raw_tokens(text: str) -> list[str]:
    return [
        token
        for token in _WORD_RE.findall(_normalize_text(text))
        if token not in _STOPWORDS
    ]


def _mapped_tokens(tokens: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(_RELATION_SYNONYMS.get(token, token) for token in tokens))


def _content_tokens(text: str) -> set[str]:
    result: set[str] = set()
    for token in _WORD_RE.findall(_normalize_text(text)):
        if token in _STOPWORDS:
            continue
        result.add(_RELATION_SYNONYMS.get(token, token))
    return result


def _name_score(person_name: str, question_norm: str, raw_tokens: Sequence[str]) -> float:
    normalized = _normalize_text(person_name).strip()
    if not normalized or normalized in {"sin nombre", "anonimo"}:
        return 0.0
    if re.search(rf"(?<!\w){re.escape(normalized)}(?!\w)", question_norm):
        return 1.0
    name_tokens = set(_WORD_RE.findall(normalized))
    if not name_tokens or not raw_tokens:
        return 0.0
    query_tokens = set(raw_tokens)
    matched = len(name_tokens & query_tokens)
    if matched == 0:
        return 0.0
    score = 0.75 * (matched / max(1, len(query_tokens))) + 0.25 * (
        matched / len(name_tokens)
    )
    return min(0.95, score)


def _content_score(query_tokens: Sequence[str], content: str) -> float:
    if not query_tokens or not content:
        return 0.0
    document_tokens = _content_tokens(content)
    if not document_tokens:
        return 0.0
    matched = sum(1 for token in query_tokens if token in document_tokens)
    return matched / max(1, len(query_tokens))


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

    @staticmethod
    def _relation_targets(
        subgraph: SubgraphView,
        kinds: set[str],
        named_ids: set[UUID],
    ) -> set[UUID]:
        children_of: dict[UUID, set[UUID]] = {}
        parents_of: dict[UUID, set[UUID]] = {}
        partners_of: dict[UUID, set[UUID]] = {}
        for link in subgraph.links:
            if link.kind == "parent_child":
                children_of.setdefault(link.source_person_id, set()).add(
                    link.target_person_id
                )
                parents_of.setdefault(link.target_person_id, set()).add(
                    link.source_person_id
                )
            elif link.kind == "partner":
                partners_of.setdefault(link.source_person_id, set()).add(
                    link.target_person_id
                )
                partners_of.setdefault(link.target_person_id, set()).add(
                    link.source_person_id
                )

        def siblings_of(person_id: UUID) -> set[UUID]:
            siblings: set[UUID] = set()
            for parent_id in parents_of.get(person_id, set()):
                siblings.update(children_of.get(parent_id, set()))
            siblings.discard(person_id)
            return siblings

        def uncles_of(person_id: UUID) -> set[UUID]:
            uncles: set[UUID] = set()
            for parent_id in parents_of.get(person_id, set()):
                uncles.update(siblings_of(parent_id))
            return uncles

        def grandparents_of(person_id: UUID) -> set[UUID]:
            result: set[UUID] = set()
            for parent_id in parents_of.get(person_id, set()):
                result.update(parents_of.get(parent_id, set()))
            return result

        def grandchildren_of(person_id: UUID) -> set[UUID]:
            result: set[UUID] = set()
            for child_id in children_of.get(person_id, set()):
                result.update(children_of.get(child_id, set()))
            return result

        def target_for_kind(person_id: UUID, kind: str) -> set[UUID]:
            if kind == "parent":
                return set(parents_of.get(person_id, set()))
            if kind == "child":
                return set(children_of.get(person_id, set()))
            if kind == "grandparent":
                return grandparents_of(person_id)
            if kind == "grandchild":
                return grandchildren_of(person_id)
            if kind == "partner":
                return set(partners_of.get(person_id, set()))
            if kind == "sibling":
                return siblings_of(person_id)
            if kind == "uncle":
                return uncles_of(person_id)
            if kind == "cousin":
                cousins: set[UUID] = set()
                for uncle_id in uncles_of(person_id):
                    cousins.update(children_of.get(uncle_id, set()))
                return cousins
            return set()

        targets: set[UUID] = set()
        if named_ids:
            for person_id in named_ids:
                for kind in kinds:
                    targets.update(target_for_kind(person_id, kind))
            return targets

        all_persons = {person.id for person in subgraph.persons}
        for kind in kinds:
            if kind == "parent":
                targets.update(children_of.keys())
            elif kind == "child":
                targets.update(parents_of.keys())
            elif kind == "grandparent":
                for person_id in all_persons:
                    if grandparents_of(person_id):
                        targets.update(
                            pid for pid in (grandparents_of(person_id)) if pid in all_persons
                        )
            elif kind == "grandchild":
                for person_id in all_persons:
                    targets.update(grandchildren_of(person_id))
            elif kind == "partner":
                targets.update(partners_of.keys())
            elif kind == "sibling":
                for person_id in all_persons:
                    if siblings_of(person_id):
                        targets.add(person_id)
            elif kind == "uncle":
                for person_id in all_persons:
                    targets.update(uncles_of(person_id))
            elif kind == "cousin":
                for person_id in all_persons:
                    for uncle_id in uncles_of(person_id):
                        targets.update(children_of.get(uncle_id, set()))
        return {person_id for person_id in targets if person_id in all_persons}

    async def _rerank_hits(
        self,
        tree_id: UUID,
        subgraph: SubgraphView,
        raw_hits: Sequence[VectorSearchResult],
        question: str,
    ) -> list[VectorSearchResult]:
        persons_by_id = {person.id: person for person in subgraph.persons}
        question_norm = _normalize_text(question)
        raw_tokens = _raw_tokens(question)
        mapped_tokens = _mapped_tokens(raw_tokens)
        relation_kinds = {token for token in mapped_tokens if token in _RELATION_KINDS}
        name_scores = {
            person.id: _name_score(person.display_name, question_norm, raw_tokens)
            for person in subgraph.persons
        }
        best_name_score = max(name_scores.values(), default=0.0)
        named_ids = {
            person_id
            for person_id, score in name_scores.items()
            if score >= 0.45 and (score >= best_name_score * 0.8 or score >= 0.99)
        }
        relation_targets = (
            self._relation_targets(subgraph, relation_kinds, named_ids)
            if relation_kinds
            else set()
        )

        vector_scores: dict[UUID, float] = {}
        raw_content_by_person: dict[UUID, str] = {}
        for hit in raw_hits:
            if hit.person_id not in persons_by_id:
                continue
            score = max(0.0, min(1.0, float(hit.score)))
            if score > vector_scores.get(hit.person_id, 0.0):
                vector_scores[hit.person_id] = score
            if hit.content and hit.person_id not in raw_content_by_person:
                raw_content_by_person[hit.person_id] = hit.content

        documents: list[object] = []
        list_documents = getattr(self._vector_store, "list_documents", None)
        if callable(list_documents):
            try:
                documents = list(await list_documents(tree_id))
            except Exception:
                documents = []
        docs_by_person: dict[UUID, tuple[UUID, str]] = {}
        for document in documents:
            person_id = getattr(document, "person_id", None)
            document_id = getattr(document, "id", None)
            content = getattr(document, "content", None)
            if (
                isinstance(person_id, UUID)
                and isinstance(document_id, UUID)
                and isinstance(content, str)
                and person_id in persons_by_id
            ):
                docs_by_person[person_id] = (document_id, content)

        results: list[VectorSearchResult] = []
        for person in subgraph.persons:
            doc = docs_by_person.get(person.id)
            content = (
                doc[1]
                if doc is not None
                else raw_content_by_person.get(person.id, "")
            )
            name_score = name_scores[person.id]
            content_match = _content_score(mapped_tokens, content)
            lexical = max(name_score, 0.45 * name_score + 0.55 * content_match)
            is_relation_target = person.id in relation_targets
            if is_relation_target:
                lexical = max(lexical, 0.95)
            vector_score = vector_scores.get(person.id, 0.0)
            combined = 0.55 * lexical + 0.35 * vector_score
            if is_relation_target:
                combined += 0.25
            if name_score >= 0.99:
                combined += 0.1
            if combined <= _MIN_CANDIDATE_SCORE:
                continue
            document_id = (
                doc[0] if doc is not None else uuid5(NAMESPACE_URL, str(person.id))
            )
            results.append(
                VectorSearchResult(
                    document_id=document_id,
                    tree_id=tree_id,
                    person_id=person.id,
                    content=content,
                    score=round(combined, 6),
                    metadata=(
                        {"relation_target": True} if is_relation_target else {}
                    ),
                )
            )
        results.sort(key=lambda item: (-item.score, str(item.person_id)))
        return results[: max(SEARCH_LIMIT * 2, MAX_CONTEXT_PERSONS)]

    def _build_entries(
        self,
        subgraph: SubgraphView,
        hits: Sequence[VectorSearchResult],
        focus_person_id: UUID | None,
        *,
        expand_neighbors: bool = True,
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

        if expand_neighbors:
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
        question: str,
        entries: Sequence[_ContextEntry],
        total_persons: int = 0,
    ) -> list[ChatMessage]:
        context_lines = "\n".join(entry.block() for entry in entries)
        user_content = (
            f"Pregunta: {question}\n\nContexto:\n{context_lines}\n\n"
            f"Datos del árbol: personas_activas={total_persons}"
        )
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
            subgraph = await self._tree_service.get_subgraph(tree_id)
            hits = await self._rerank_hits(
                tree_id, subgraph, raw_hits, cleaned_question
            )
            has_relation_targets = any(
                hit.metadata.get("relation_target") is True for hit in hits
            )
            entries = self._build_entries(
                subgraph,
                hits,
                person_id,
                expand_neighbors=not has_relation_targets,
            )
            messages = self._build_messages(
                cleaned_question, entries, len(subgraph.persons)
            )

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
