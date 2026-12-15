"""Unit tests for the Graph-RAG streaming query service."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from tree_app.application.ai.query_service import (
    MAX_CONTEXT_PERSONS,
    AiCitation,
    AiQueryEvent,
    AiQueryService,
)
from tree_app.application.dto import LinkView, SubgraphView
from tree_app.application.ports.llm import (
    ChatMessage,
    LLMUnavailableError,
    ProviderError,
)
from tree_app.application.ports.vector import VectorSearchResult
from tree_app.domain.entities.person import Person
from tree_app.domain.entities.tree import Tree
from tree_app.domain.errors import NotFoundError, ValidationError
from tree_app.infrastructure.config import Settings
from tree_app.infrastructure.vector.embeddings import DeterministicHashEmbedding

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


class FakeTreeService:
    def __init__(self, subgraph: SubgraphView) -> None:
        self.subgraph = subgraph
        self.trees = {subgraph.tree.id: subgraph.tree}
        self.persons = {person.id: person for person in subgraph.persons}
        self.calls: list[tuple[str, dict[str, object]]] = []

    async def get_tree(self, tree_id: UUID) -> Tree:
        self.calls.append(("get_tree", {"tree_id": tree_id}))
        tree = self.trees.get(tree_id)
        if tree is None:
            raise NotFoundError("Tree not found")
        return tree

    async def get_person(self, person_id: UUID) -> Person:
        self.calls.append(("get_person", {"person_id": person_id}))
        person = self.persons.get(person_id)
        if person is None:
            raise NotFoundError("Person not found")
        return person

    async def get_subgraph(
        self,
        tree_id: UUID,
        root_person_id: UUID | None = None,
        depth: int = 12,
    ) -> SubgraphView:
        self.calls.append(
            (
                "get_subgraph",
                {
                    "tree_id": tree_id,
                    "root_person_id": root_person_id,
                    "depth": depth,
                },
            )
        )
        if tree_id not in self.trees:
            raise NotFoundError("Tree not found")
        return self.subgraph


class FakeEmbedding:
    def __init__(self, vector: list[float] | None = None) -> None:
        self.vector = vector or [0.25, 0.5]
        self.queries: list[str] = []

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [list(self.vector) for _ in texts]

    async def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return list(self.vector)


class FakeVectorStore:
    def __init__(
        self,
        hits: list[VectorSearchResult] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.hits = hits or []
        self.error = error
        self.calls: list[dict[str, object]] = []

    async def search_similar(
        self,
        tree_id: UUID,
        query_embedding: Sequence[float],
        limit: int = 5,
        min_score: float | None = None,
    ) -> list[VectorSearchResult]:
        self.calls.append(
            {
                "tree_id": tree_id,
                "query_embedding": list(query_embedding),
                "limit": limit,
                "min_score": min_score,
            }
        )
        if self.error is not None:
            raise self.error
        return list(self.hits)


class FakeLLM:
    def __init__(
        self,
        chunks: list[str] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.chunks = chunks if chunks is not None else ["Hola"]
        self.error = error
        self.messages: list[list[ChatMessage]] = []

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> str:
        del temperature, max_tokens
        return "".join([chunk async for chunk in self.stream(messages)])

    async def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        del temperature, max_tokens
        self.messages.append(list(messages))
        if self.error is not None:
            raise self.error
        for chunk in self.chunks:
            yield chunk


def _link(
    tree_id: UUID, source: Person, target: Person, kind: str = "partner"
) -> LinkView:
    return LinkView(
        id=f"{kind}:{source.id}:{target.id}",
        tree_id=tree_id,
        kind=kind,
        source_person_id=source.id,
        target_person_id=target.id,
        union_id=uuid4(),
    )


def _subgraph(
    names: list[str], links: list[tuple[int, int, str]] | None = None
) -> tuple[SubgraphView, list[Person]]:
    tree = Tree(id=uuid4(), name="Familia", created_at=NOW, updated_at=NOW)
    persons = [
        Person.create(
            tree.id,
            name,
            notes=f"Notas de {name}",
            now=NOW,
        )
        for name in names
    ]
    link_views = [
        _link(tree.id, persons[source], persons[target], kind)
        for source, target, kind in (links or [])
    ]
    return (
        SubgraphView(
            tree=tree, persons=persons, unions=[], links=link_views
        ),
        persons,
    )


def _hit(
    tree_id: UUID,
    person: Person,
    content: str,
    score: float = 0.9,
) -> VectorSearchResult:
    return VectorSearchResult(
        document_id=uuid4(),
        tree_id=tree_id,
        person_id=person.id,
        content=content,
        score=score,
    )


async def _collect(
    service: AiQueryService,
    tree_id: UUID,
    question: str,
    person_id: UUID | None = None,
) -> list[tuple[str, dict[str, object]]]:
    return [
        event
        async for event in service.stream_query(
            tree_id, question, person_id=person_id
        )
    ]


async def test_hybrid_query_uses_hit_plus_neighbors_and_focus_with_citations() -> None:
    subgraph, persons = _subgraph(
        ["Ana", "Beto", "Carla", "Dora", "Elena"],
        [(0, 1, "partner"), (2, 3, "parent_child")],
    )
    ana, beto, carla, dora, elena = persons
    tree_id = subgraph.tree.id
    hit = _hit(
        tree_id,
        ana,
        "Nombre: Ana | Notas: paleontología jurásica",
    )
    ghost = VectorSearchResult(
        document_id=uuid4(),
        tree_id=tree_id,
        person_id=uuid4(),
        content="fantasma",
        score=0.99,
    )
    zero_hit = _hit(tree_id, beto, "Nombre: Beto | Notas: cero", score=0.0)
    store = FakeVectorStore([ghost, hit, zero_hit])
    embedding = FakeEmbedding([0.1, 0.2])
    chunks = [
        f"Según el árbol: [{ana.id} / -] Ana ",
        f"y [{dora.id} / -] Dora. Repito [{ana.id} / -].",
    ]
    llm = FakeLLM(chunks)
    service = AiQueryService(
        FakeTreeService(subgraph),  # type: ignore[arg-type]
        store,  # type: ignore[arg-type]
        embedding,
        llm,
        Settings(_env_file=None),
    )

    events = await _collect(
        service, tree_id, "  ¿Quién es Ana?  ", person_id=dora.id
    )

    assert store.calls == [
        {
            "tree_id": tree_id,
            "query_embedding": [0.1, 0.2],
            "limit": 6,
            "min_score": 0.0,
        }
    ]
    assert embedding.queries == ["¿Quién es Ana?"]
    assert [name for name, _ in events] == [
        "token",
        "token",
        "citation",
        "citation",
        "done",
    ]
    assert "".join(
        str(data["text"]) for name, data in events if name == "token"
    ) == "".join(chunks)
    citations = [data for name, data in events if name == "citation"]
    assert citations == [
        {
            "person_id": str(ana.id),
            "source_id": None,
            "label": "Ana",
        },
        {
            "person_id": str(dora.id),
            "source_id": None,
            "label": "Dora",
        },
    ]
    done = events[-1][1]
    assert done["answer"] == "".join(chunks)
    assert done["citations"] == citations

    assert len(llm.messages) == 1
    system, user = llm.messages[0]
    assert system.role == "system"
    assert "Respondé solo con el contexto del árbol" in system.content
    assert user.role == "user"
    assert user.content.startswith("Pregunta: ¿Quién es Ana?\n\nContexto:\n")
    assert f"- [{ana.id} / -] Nombre: Ana | Notas: paleontología jurásica" in user.content
    assert f"- [{beto.id} / -]" in user.content
    assert f"- [{carla.id} / -]" in user.content
    assert f"- [{dora.id} / -]" in user.content
    # Elena has no hit, no focus and no link to seeds: excluded.
    assert str(elena.id) not in user.content


async def test_focus_person_is_prioritized_and_uses_fresh_narrative() -> None:
    subgraph, persons = _subgraph(
        ["Ana", "Dora", "Carla"],
        [(1, 2, "parent_child")],
    )
    subgraph.persons[1] = Person(
        id=persons[1].id,
        tree_id=subgraph.tree.id,
        display_name="Dora",
        notes="Notas nuevas de Dora",
        created_at=NOW,
        updated_at=NOW,
    )
    subgraph.persons[0] = persons[0]
    ana, dora, carla = subgraph.persons
    hit_dora = _hit(
        subgraph.tree.id,
        dora,
        "Nombre: Dora | Notas: contenido viejo indexado",
    )
    hit_ana = _hit(
        subgraph.tree.id, ana, "Nombre: Ana | Notas: Notas de Ana", score=0.8
    )
    llm = FakeLLM([f"[{dora.id} / -] Dora"])
    service = AiQueryService(
        FakeTreeService(subgraph),  # type: ignore[arg-type]
        FakeVectorStore([hit_ana, hit_dora]),  # type: ignore[arg-type]
        FakeEmbedding(),
        llm,
        Settings(_env_file=None),
    )

    events = await _collect(
        service, subgraph.tree.id, "¿Quién es Dora?", person_id=dora.id
    )
    user_prompt = llm.messages[0][1].content
    assert user_prompt.index(str(dora.id)) < user_prompt.index(str(ana.id))
    assert "Notas nuevas de Dora" in user_prompt
    assert "contenido viejo indexado" not in user_prompt
    assert f"- [{carla.id} / -]" in user_prompt
    assert any(name == "citation" for name, _ in events)
    assert events[-1][1]["citations"][0]["person_id"] == str(dora.id)


async def test_citation_extraction_handles_source_ids_unknown_and_invalid() -> None:
    subgraph, persons = _subgraph(["Ana"])
    ana = persons[0]
    source_id = uuid4()
    unknown = uuid4()
    answer = (
        f"Texto [{ana.id} / {source_id}] [{unknown} / -] "
        f"[{'-' * 36} / -] [{ana.id} / -]"
    )
    llm = FakeLLM([answer])
    service = AiQueryService(
        FakeTreeService(subgraph),  # type: ignore[arg-type]
        FakeVectorStore([_hit(subgraph.tree.id, ana, "Nombre: Ana")]),  # type: ignore[arg-type]
        FakeEmbedding(),
        llm,
        Settings(_env_file=None),
    )
    answer_text, citations = await service.collect_stream(
        subgraph.tree.id, "¿Ana?"
    )
    assert answer_text == answer
    assert [(c.person_id, c.source_id, c.label) for c in citations] == [
        (ana.id, source_id, "Ana"),
        (unknown, None, "Persona"),
        (ana.id, None, "Ana"),
    ]
    assert citations[0].to_dict() == {
        "person_id": str(ana.id),
        "source_id": str(source_id),
        "label": "Ana",
    }


async def test_citation_fallback_uses_top_context_persons() -> None:
    subgraph, persons = _subgraph(["Ana", "Beto", "Carla", "Dora"])
    tree_id = subgraph.tree.id
    hits = [
        _hit(tree_id, persons[3], "Nombre: Dora", score=0.9),
        _hit(tree_id, persons[0], "Nombre: Ana", score=0.8),
        _hit(tree_id, persons[1], "Nombre: Beto", score=0.7),
        _hit(tree_id, persons[2], "Nombre: Carla", score=0.6),
    ]
    llm = FakeLLM(["Respuesta sin marcadores."])
    service = AiQueryService(
        FakeTreeService(subgraph),  # type: ignore[arg-type]
        FakeVectorStore(hits),  # type: ignore[arg-type]
        FakeEmbedding(),
        llm,
        Settings(_env_file=None),
    )
    events = await _collect(service, tree_id, "pregunta")
    citations = [data for name, data in events if name == "citation"]
    assert [item["label"] for item in citations] == ["Dora", "Ana", "Beto"]
    assert events[-1][1]["citations"] == citations
    assert await service.answer(tree_id, "pregunta") == "Respuesta sin marcadores."


async def test_no_context_yields_no_citations() -> None:
    subgraph, persons = _subgraph(["Ana"])
    ana = persons[0]
    tree_id = subgraph.tree.id
    llm = FakeLLM(["No encontré información en el árbol para esa pregunta."])
    service = AiQueryService(
        FakeTreeService(subgraph),  # type: ignore[arg-type]
        FakeVectorStore(
            [
                _hit(tree_id, ana, "Nombre: Ana", score=0.0),
            ]
        ),  # type: ignore[arg-type]
        FakeEmbedding(),
        llm,
        Settings(_env_file=None),
    )
    events = await _collect(service, tree_id, "fotosíntesis clorofila")
    assert all(name != "citation" for name, _ in events)
    created = [name for name, _ in events]
    assert created[0] == "token"
    assert created[-1] == "done"
    assert events[-1][1]["citations"] == []
    assert "Contexto:\n" in llm.messages[0][1].content
    assert str(ana.id) not in llm.messages[0][1].content


async def test_context_is_limited_to_max_persons() -> None:
    names = [f"Persona {index}" for index in range(MAX_CONTEXT_PERSONS + 4)]
    links = [(0, index, "partner") for index in range(1, len(names))]
    subgraph, persons = _subgraph(names, links)
    llm = FakeLLM(["Sin citas."])
    service = AiQueryService(
        FakeTreeService(subgraph),  # type: ignore[arg-type]
        FakeVectorStore(
            [_hit(subgraph.tree.id, persons[0], "Nombre: Persona 0")]
        ),  # type: ignore[arg-type]
        FakeEmbedding(),
        llm,
        Settings(_env_file=None),
    )
    await _collect(service, subgraph.tree.id, "pregunta")
    user_prompt = llm.messages[0][1].content
    markers = [name for name in names if f"[{persons[names.index(name)].id} / -]" in user_prompt]
    assert len(markers) == MAX_CONTEXT_PERSONS


@pytest.mark.parametrize(
    "question",
    ["", "   ", "x" * 1001],
)
async def test_question_validation_errors(question: str) -> None:
    subgraph, _ = _subgraph(["Ana"])
    service = AiQueryService(
        FakeTreeService(subgraph),  # type: ignore[arg-type]
        FakeVectorStore(),  # type: ignore[arg-type]
        FakeEmbedding(),
        FakeLLM(),
        Settings(_env_file=None),
    )
    with pytest.raises(ValidationError):
        await service.validate_query(subgraph.tree.id, question)
    with pytest.raises(ValidationError):
        await _collect(service, subgraph.tree.id, question)


async def test_tree_and_focus_validation_errors() -> None:
    subgraph, persons = _subgraph(["Ana"])
    tree_service = FakeTreeService(subgraph)
    other_tree = Tree(
        id=uuid4(), name="Otro", created_at=NOW, updated_at=NOW
    )
    tree_service.trees[other_tree.id] = other_tree
    other_person = Person.create(other_tree.id, "Externa", now=NOW)
    tree_service.persons[other_person.id] = other_person
    service = AiQueryService(
        tree_service,  # type: ignore[arg-type]
        FakeVectorStore(),  # type: ignore[arg-type]
        FakeEmbedding(),
        FakeLLM(),
        Settings(_env_file=None),
    )
    missing_tree = uuid4()
    with pytest.raises(NotFoundError):
        await service.validate_query(missing_tree, "¿Ana?")
    with pytest.raises(NotFoundError):
        await _collect(service, missing_tree, "¿Ana?")

    with pytest.raises(NotFoundError):
        await service.validate_query(
            subgraph.tree.id, "¿Ana?", person_id=uuid4()
        )
    with pytest.raises(NotFoundError):
        await service.validate_query(
            subgraph.tree.id, "¿Ana?", person_id=other_person.id
        )
    with pytest.raises(NotFoundError):
        await _collect(
            service,
            subgraph.tree.id,
            "¿Ana?",
            person_id=other_person.id,
        )
    # Valid focus passing through validate_query.
    await service.validate_query(
        subgraph.tree.id, "¿Ana?", person_id=persons[0].id
    )


async def test_llm_or_retrieval_errors_emit_error_event() -> None:
    subgraph, _ = _subgraph(["Ana"])
    tree_id = subgraph.tree.id
    llm = FakeLLM(error=ProviderError("LLM caído", code="llm_unavailable"))
    service = AiQueryService(
        FakeTreeService(subgraph),  # type: ignore[arg-type]
        FakeVectorStore(),  # type: ignore[arg-type]
        FakeEmbedding(),
        llm,
        Settings(_env_file=None),
    )
    events = await _collect(service, tree_id, "¿Ana?")
    assert events == [("error", {"detail": "LLM caído"})]
    with pytest.raises(LLMUnavailableError):
        await service.collect_stream(tree_id, "¿Ana?")

    retrieval_error = AiQueryService(
        FakeTreeService(subgraph),  # type: ignore[arg-type]
        FakeVectorStore(error=RuntimeError("vector down")),  # type: ignore[arg-type]
        FakeEmbedding(),
        FakeLLM(),
        Settings(_env_file=None),
    )
    events = await _collect(retrieval_error, tree_id, "¿Ana?")
    assert events == [("error", {"detail": "vector down"})]


def test_dtos_and_real_embedding_protocol() -> None:
    citation = AiCitation(person_id=None, source_id=None, label="Árbol")
    assert citation.to_dict() == {
        "person_id": None,
        "source_id": None,
        "label": "Árbol",
    }
    event = AiQueryEvent(event="done", data={"answer": "ok"})
    assert event.event == "done"
    embedding = DeterministicHashEmbedding(dim=8)
    service = AiQueryService(
        FakeTreeService(_subgraph(["Ana"])[0]),  # type: ignore[arg-type]
        FakeVectorStore(),  # type: ignore[arg-type]
        embedding,
        FakeLLM(),
        Settings(_env_file=None),
    )
    assert service is not None


async def test_lexical_rerank_prefers_exact_person_name_over_relatives() -> None:
    subgraph, persons = _subgraph(["Maria Isabel Figueroa", "Alan Dario Miksys"])
    maria, alan = persons
    tree_id = subgraph.tree.id
    hits = [
        _hit(
            tree_id,
            alan,
            "Nombre: Alan Dario Miksys | Padres: Maria Isabel Figueroa",
            score=0.95,
        ),
        _hit(
            tree_id,
            maria,
            "Nombre: Maria Isabel Figueroa | Notas: docente",
            score=0.4,
        ),
    ]
    llm = FakeLLM(["ok"])
    service = AiQueryService(
        FakeTreeService(subgraph),  # type: ignore[arg-type]
        FakeVectorStore(hits),  # type: ignore[arg-type]
        FakeEmbedding(),
        llm,
        Settings(_env_file=None),
    )

    await _collect(service, tree_id, "¿Quién es Maria Isabel Figueroa?")
    prompt = llm.messages[0][1].content
    assert prompt.index(str(maria.id)) < prompt.index(str(alan.id))


async def test_relation_question_targets_father_of_named_person() -> None:
    subgraph, persons = _subgraph(
        ["Carlos", "Matias"], [(0, 1, "parent_child")]
    )
    carlos, matias = persons
    tree_id = subgraph.tree.id
    llm = FakeLLM(["ok"])
    service = AiQueryService(
        FakeTreeService(subgraph),  # type: ignore[arg-type]
        FakeVectorStore([]),  # type: ignore[arg-type]
        FakeEmbedding(),
        llm,
        Settings(_env_file=None),
    )

    await _collect(service, tree_id, "¿Quién es el padre de Matias?")
    prompt = llm.messages[0][1].content
    assert prompt.index(str(carlos.id)) < prompt.index(str(matias.id))


async def test_grandparents_question_prioritizes_grandparents() -> None:
    subgraph, persons = _subgraph(
        ["Abuelo", "Padre", "Nieto"],
        [(0, 1, "parent_child"), (1, 2, "parent_child")],
    )
    abuelo, padre, nieto = persons
    tree_id = subgraph.tree.id
    llm = FakeLLM(["ok"])
    service = AiQueryService(
        FakeTreeService(subgraph),  # type: ignore[arg-type]
        FakeVectorStore([]),  # type: ignore[arg-type]
        FakeEmbedding(),
        llm,
        Settings(_env_file=None),
    )

    await _collect(service, tree_id, "¿Quiénes son los abuelos?")
    prompt = llm.messages[0][1].content
    assert str(abuelo.id) in prompt
    assert str(padre.id) not in prompt
    assert str(nieto.id) not in prompt


async def test_count_question_is_answered_by_deterministic_fake() -> None:
    from tree_app.infrastructure.ai.deterministic import DeterministicFakeLLM

    subgraph, _ = _subgraph(["Ana", "Beto", "Carla"])
    service = AiQueryService(
        FakeTreeService(subgraph),  # type: ignore[arg-type]
        FakeVectorStore([]),  # type: ignore[arg-type]
        FakeEmbedding(),
        DeterministicFakeLLM(),
        Settings(_env_file=None),
    )

    answer, citations = await service.collect_stream(
        subgraph.tree.id, "¿Cuántas personas hay en el árbol?"
    )
    assert answer == "El árbol tiene 3 personas activas."
    assert citations == []
