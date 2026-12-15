"""Unit tests for the SourceCitation domain entity."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from tree_app.domain import SourceCitation, ValidationError

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def test_source_citation_create_normalizes_fields() -> None:
    tree_id = uuid4()
    person_id = uuid4()
    media_id = uuid4()
    source = SourceCitation.create(
        tree_id,
        person_id=person_id,
        media_object_id=media_id,
        title="  Acta de nacimiento  ",
        url="  https://example.com/acta.pdf  ",
        citation_text="  Registro civil  ",
        now=NOW,
    )
    assert source.tree_id == tree_id
    assert source.person_id == person_id
    assert source.media_object_id == media_id
    assert source.title == "Acta de nacimiento"
    assert source.url == "https://example.com/acta.pdf"
    assert source.citation_text == "Registro civil"
    assert source.created_at == NOW
    assert source.updated_at == NOW


def test_source_citation_optional_fields_can_be_blank() -> None:
    source = SourceCitation.create(
        uuid4(), title="Sin adjuntos", url="   ", citation_text="   ", now=NOW
    )
    assert source.person_id is None
    assert source.media_object_id is None
    assert source.url is None
    assert source.citation_text is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("title", ""),
        ("title", "   "),
        ("title", "x" * 301),
        ("url", "not a url"),
        ("url", "https://" + "x" * 2050),
        ("citation_text", "x" * 5001),
        ("person_id", "bad"),
        ("media_object_id", "bad"),
    ],
)
def test_source_citation_rejects_invalid_fields(field: str, value: object) -> None:
    kwargs: dict[str, object] = {"title": "Acta", "now": NOW}
    kwargs[field] = value
    with pytest.raises(ValidationError):
        SourceCitation.create(uuid4(), **kwargs)  # type: ignore[arg-type]


def test_source_citation_updated_at_cannot_precede_created_at() -> None:
    created = datetime(2026, 1, 2, tzinfo=UTC)
    updated = datetime(2026, 1, 1, tzinfo=UTC)
    with pytest.raises(ValidationError):
        SourceCitation(
            id=uuid4(),
            tree_id=uuid4(),
            person_id=None,
            media_object_id=None,
            title="Acta",
            url=None,
            citation_text=None,
            created_at=created,
            updated_at=updated,
        )


def test_source_citation_rejects_invalid_timestamps() -> None:
    with pytest.raises(ValidationError):
        SourceCitation.create(uuid4(), title="Acta", now="not-a-date")  # type: ignore[arg-type]
