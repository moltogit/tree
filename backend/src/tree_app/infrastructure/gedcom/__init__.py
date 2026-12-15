"""GEDCOM 5.5.1 / 7.0 anti-corruption layer.

The package isolates the external GEDCOM line format from the domain graph:
``parser`` turns text into an intermediate typed model, ``exporter`` serializes
a graph view back to GEDCOM text and ``service`` orchestrates snapshot-backed
imports and exports.
"""

from tree_app.infrastructure.gedcom.exporter import export_subgraph
from tree_app.infrastructure.gedcom.models import (
    GedcomDocument,
    GedcomFamily,
    GedcomPerson,
)
from tree_app.infrastructure.gedcom.parser import parse_gedcom
from tree_app.infrastructure.gedcom.service import GedcomService

__all__ = [
    "GedcomDocument",
    "GedcomFamily",
    "GedcomPerson",
    "GedcomService",
    "export_subgraph",
    "parse_gedcom",
]
