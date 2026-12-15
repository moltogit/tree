"""Stable Spanish narrative builder for person-context RAG documents."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from tree_app.application.dto import SubgraphView
from tree_app.domain.entities.person import Person
from tree_app.domain.sources import SourceCitation
from tree_app.domain.value_objects.person_values import Gender

_GENDER_LABELS: dict[Gender, str] = {
    Gender.UNKNOWN: "desconocido",
    Gender.MALE: "masculino",
    Gender.FEMALE: "femenino",
    Gender.OTHER: "otro",
}


def _year(value: object) -> int | None:
    if value is None:
        return None
    year = getattr(value, "year", None)
    return year if isinstance(year, int) else None


def _relative_label(person: Person) -> str:
    birth_year = _year(person.birth_date)
    death_year = _year(person.death_date)
    if birth_year is not None and death_year is not None:
        return f"{person.display_name} ({birth_year}-{death_year})"
    if birth_year is not None:
        return f"{person.display_name} ({birth_year})"
    if death_year is not None:
        return f"{person.display_name} (†{death_year})"
    return person.display_name


def _format_relatives(
    ids: set[UUID], persons_by_id: dict[UUID, Person]
) -> str:
    labels: list[str] = []
    for person_id in ids:
        relative = persons_by_id.get(person_id)
        if relative is None:
            continue
        labels.append(_relative_label(relative))
    labels.sort(key=lambda label: (label.casefold(), label))
    return ", ".join(labels)


def build_person_context(
    subgraph: SubgraphView,
    person: Person,
    sources: Sequence[SourceCitation] = (),
) -> tuple[str, dict[str, object]]:
    """Build a stable narrative text and metadata for a person.

    Notes are included verbatim so editing them changes the indexed content.
    Relative names include their birth/death years when available.
    """
    persons_by_id = {item.id: item for item in subgraph.persons}
    parent_ids: set[UUID] = set()
    partner_ids: set[UUID] = set()
    child_ids: set[UUID] = set()

    for union in subgraph.unions:
        if person.id in union.children:
            parent_ids.update(
                partner_id
                for partner_id in union.partners
                if partner_id != person.id
            )
        if person.id in union.partners:
            partner_ids.update(
                partner_id
                for partner_id in union.partners
                if partner_id != person.id
            )
            child_ids.update(union.children)

    lines: list[str] = [
        f"Nombre: {person.display_name}",
        f"Género: {_GENDER_LABELS.get(person.gender, person.gender.value)}",
    ]
    if person.birth_date is not None:
        lines.append(f"Fecha de nacimiento: {person.birth_date.raw}")
    if person.death_date is not None:
        lines.append(f"Fecha de fallecimiento: {person.death_date.raw}")
    if person.birth_place:
        lines.append(f"Lugar de nacimiento: {person.birth_place}")
    if person.death_place:
        lines.append(f"Lugar de fallecimiento: {person.death_place}")
    if person.notes:
        lines.append(f"Notas: {person.notes}")

    parents = _format_relatives(parent_ids - {person.id}, persons_by_id)
    partners = _format_relatives(partner_ids - {person.id}, persons_by_id)
    children = _format_relatives(child_ids - {person.id}, persons_by_id)
    if parents:
        lines.append(f"Padres: {parents}")
    if partners:
        lines.append(f"Parejas: {partners}")
    if children:
        lines.append(f"Hijos/as: {children}")
    if not (parents or partners or children):
        lines.append("Sin vínculos familiares registrados.")

    ordered_sources = sorted(
        sources,
        key=lambda source: (source.title.casefold(), source.url or "", str(source.id)),
    )
    if ordered_sources:
        lines.append("Fuentes:")
        for source in ordered_sources:
            entry = f"- {source.title}"
            if source.url:
                entry += f" ({source.url})"
            if source.citation_text:
                entry += f": {source.citation_text}"
            lines.append(entry)

    metadata: dict[str, object] = {
        "person_id": str(person.id),
        "tree_id": str(person.tree_id),
        "name": person.display_name,
        "gender": person.gender.value,
    }
    birth_year = _year(person.birth_date)
    death_year = _year(person.death_date)
    if birth_year is not None:
        metadata["birth_year"] = birth_year
    if death_year is not None:
        metadata["death_year"] = death_year
    if person.birth_place:
        metadata["birth_place"] = person.birth_place
    if person.death_place:
        metadata["death_place"] = person.death_place
    return "\n".join(lines), metadata
