"""Core data models for the corpus ingestion pipeline.

Ported faithfully from the Lino documentation-assistant `_ingest` package:

- ``DocumentSection`` mirrors ``_sections.DocumentSection``.
- ``Chunk`` mirrors ``_chunker.ExternalChunk`` (renamed for the standalone tool).
"""

from dataclasses import dataclass

# Bumped only when the on-disk corpus JSON contract changes in a
# backward-incompatible way. Lino's loader pins this value.
CORPUS_FORMAT_VERSION = 1


@dataclass(frozen=True)
class DocumentSection:
    heading_level: int
    heading_text: str
    anchor_id: str
    page_number: int | None
    text: str


@dataclass(frozen=True)
class Chunk:
    source_id: str
    title: str
    path: str
    url: str
    citation: str
    breadcrumbs: tuple[str, ...]
    parent_title: str
    parent_path: str
    domain_tags: tuple[str, ...]
    content: str
