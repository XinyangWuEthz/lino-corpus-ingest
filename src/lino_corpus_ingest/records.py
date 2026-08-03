"""Chunk -> Lino corpus record shape.

``chunk_to_record`` is ported from ``_ingest/_records.py``. The returned dict is
the exact record shape that Lino's corpus loader accepts, so it MUST NOT drift.

``taxonomy_fields`` appends the four Lino taxonomy keys, but only the ones a
registry entry actually declares. An omitted key is not a gap: Lino's loader
infers it from ``source_type``/``product_scope``, so emitting a value we never
configured would replace that inference with a guess.
"""

from .models import Chunk
from .registry import Source


def taxonomy_fields(entry: Source) -> dict[str, object]:
    fields: dict[str, object] = {}
    if entry.source_technology:
        fields["source_technology"] = entry.source_technology
    if entry.applicable_technologies:
        fields["applicable_technologies"] = list(entry.applicable_technologies)
    if entry.claim_types:
        fields["claim_types"] = list(entry.claim_types)
    if entry.transferability:
        fields["transferability"] = entry.transferability
    return fields


def chunk_to_record(chunk: Chunk, entry: Source) -> dict[str, object]:
    record: dict[str, object] = {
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
    record.update(taxonomy_fields(entry))
    return record
