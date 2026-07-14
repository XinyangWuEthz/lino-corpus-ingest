"""Chunk -> Lino corpus record shape.

``chunk_to_record`` is ported verbatim from ``_ingest/_records.py``. The
returned dict is the exact record shape that Lino's corpus loader accepts, so
it MUST NOT drift.
"""

from .models import Chunk
from .registry import Source


def chunk_to_record(chunk: Chunk, entry: Source) -> dict[str, object]:
    return {
        "source_id": chunk.source_id,
        "title": chunk.title,
        "path": chunk.path,
        "url": chunk.url,
        "content": chunk.content,
        "citation": chunk.citation,
        "breadcrumbs": list(chunk.breadcrumbs),
        "parent_title": chunk.parent_title,
        "parent_path": chunk.parent_path,
        "domain_tags": list(chunk.domain_tags),
        "keywords": [],
        "aliases": [],
        "answer_types": ["concept"],
        "source_type": entry.source_type,
        "product_scope": entry.product_scope,
        "authority_tier": entry.authority_tier,
    }
