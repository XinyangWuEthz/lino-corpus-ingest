"""Deterministic corpus assembly + atomic write.

The corpus JSON carries NO timestamps: two runs on identical input MUST produce
byte-identical files. Document order is the pipeline order (stable); any
set-derived field (``domain_tags``) is already sorted upstream.
"""

import hashlib
import json
import os
from pathlib import Path
from typing import TypedDict

from .models import CORPUS_FORMAT_VERSION


class CorpusMeta(TypedDict):
    corpus_format_version: int
    tool_version: str
    parser_version: str
    source_content_sha256: str
    document_count: int


class Corpus(TypedDict):
    version: int
    meta: CorpusMeta
    documents: list[dict[str, object]]


def source_content_sha256(source_bytes: bytes) -> str:
    """Hex sha256 of the exact fetched source bytes.

    Deterministic for identical input: concatenated page HTML for a sitemap
    source, or the raw PDF bytes for a PDF source.
    """
    return hashlib.sha256(source_bytes).hexdigest()


def build_corpus(
    documents: list[dict[str, object]],
    *,
    source_content_sha256: str,
    parser_version: str,
    tool_version: str,
) -> Corpus:
    return {
        "version": CORPUS_FORMAT_VERSION,
        "meta": {
            "corpus_format_version": CORPUS_FORMAT_VERSION,
            "tool_version": tool_version,
            "parser_version": parser_version,
            "source_content_sha256": source_content_sha256,
            "document_count": len(documents),
        },
        "documents": documents,
    }


def write_corpus(corpus: Corpus, out_path: Path) -> None:
    """Serialize ``corpus`` deterministically and write it atomically.

    Writes to a temp file in the same directory, then ``os.replace`` swaps it
    into place so a reader never sees a half-written file and the operation is
    atomic on the same filesystem.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(corpus, indent=2, ensure_ascii=False, sort_keys=False) + "\n"
    tmp_path = out_path.with_name(f".{out_path.name}.tmp")
    tmp_path.write_text(payload, encoding="utf-8")
    os.replace(tmp_path, out_path)
