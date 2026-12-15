"""Unit tests for the deterministic offline fake LLM."""

from __future__ import annotations

from uuid import uuid4

from tree_app.application.ports.llm import ChatMessage, LLMPort
from tree_app.infrastructure.ai.deterministic import DeterministicFakeLLM


def _messages_with_context(entries: list[str]) -> list[ChatMessage]:
    context = "\n".join(entries)
    return [
        ChatMessage(
            role="system",
            content="Respondé usando [person_id / source_id].",
        ),
        ChatMessage(
            role="user",
            content=f"Pregunta: ¿Quién es Ana?\n\nContexto:\n{context}",
        ),
    ]


async def test_deterministic_generate_uses_context_and_markers() -> None:
    provider = DeterministicFakeLLM()
    assert isinstance(provider, LLMPort)
    ana = uuid4()
    beto = uuid4()
    messages = _messages_with_context(
        [
            f"- [{ana} / -] Nombre: Ana | Notas: paleontología jurásica",
            f"- [{beto} / -] Nombre: Beto | Género: masculino",
            f"- [{uuid4()} / -] Nombre: Carla | Género: femenino",
        ]
    )

    first = await provider.generate(messages)
    second = await provider.generate(messages)

    assert first == second
    assert f"[{ana} / -]" in first
    assert f"[{beto} / -]" in first
    assert "Ana" in first
    assert "Beto" in first
    assert "Según la información del árbol" in first
    # Only the first two context blocks are summarized.
    assert "Nombre: Carla" not in first


async def test_deterministic_generate_without_context_does_not_invent() -> None:
    provider = DeterministicFakeLLM()
    answer = await provider.generate(
        [
            ChatMessage(role="system", content="No inventes."),
            ChatMessage(role="user", content="Pregunta: ¿Quién es Ana?\n\nContexto:\n"),
        ]
    )
    assert answer == "No encontré información en el árbol para esa pregunta."
    assert "[" not in answer

    no_section = await provider.generate(
        [ChatMessage(role="user", content="Pregunta sin sección")]
    )
    assert no_section == "No encontré información en el árbol para esa pregunta."


async def test_deterministic_stream_matches_generate_and_is_chunked() -> None:
    provider = DeterministicFakeLLM()
    ana = uuid4()
    messages = _messages_with_context(
        [f"- [{ana} / -] Nombre: Ana | Notas: " + "x" * 400]
    )

    expected = await provider.generate(messages)
    chunks: list[str] = []
    async for chunk in provider.stream(messages):
        assert chunk
        assert len(chunk) <= 24
        chunks.append(chunk)

    assert "".join(chunks) == expected
    assert len(chunks) > 1
    assert f"[{ana} / -]" in expected
    assert expected.endswith("...")


async def test_deterministic_handles_single_context_and_fallback_scan() -> None:
    provider = DeterministicFakeLLM()
    ana = uuid4()
    single = await provider.generate(
        _messages_with_context([f"- [{ana} / -] Nombre: Ana"])
    )
    assert single == f"Según la información del árbol: [{ana} / -] Nombre: Ana"

    # Fallback: a marker line without the "Contexto:" heading is still parsed.
    fallback = await provider.generate(
        [ChatMessage(role="user", content=f"- [{ana} / -] Nombre: Ana")]
    )
    assert f"[{ana} / -]" in fallback
