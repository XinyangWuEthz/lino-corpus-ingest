import json
from pathlib import Path

from lino_corpus_ingest import (
    build_corpus,
    source_content_sha256,
    validate_corpus,
    write_corpus,
)


def _record() -> dict[str, object]:
    return {
        "source_id": "x-1",
        "title": "T",
        "path": "p",
        "url": "u",
        "content": "c",
        "citation": "cit",
        "breadcrumbs": ["a"],
        "parent_title": "pt",
        "parent_path": "pp",
        "domain_tags": ["tag"],
        "keywords": [],
        "aliases": [],
        "answer_types": ["concept"],
        "source_type": "external_reference",
        "product_scope": "science",
        "authority_tier": 4,
    }


def test_build_corpus_has_no_timestamps() -> None:
    corpus = build_corpus(
        [_record()],
        source_content_sha256="a" * 64,
        parser_version="docling-parse==5.11.0",
        tool_version="0.1.0",
    )
    text = json.dumps(corpus)
    assert "timestamp" not in text.lower()
    assert "generated_at" not in text.lower()
    assert corpus["version"] == 1
    meta = corpus["meta"]
    assert isinstance(meta, dict)
    assert meta["document_count"] == 1
    assert meta["corpus_format_version"] == 1
    validate_corpus(corpus)


def test_source_content_sha256_deterministic() -> None:
    assert source_content_sha256(b"abc") == source_content_sha256(b"abc")
    assert source_content_sha256(b"abc") != source_content_sha256(b"abd")


def test_write_corpus_is_byte_identical_across_runs(tmp_path: Path) -> None:
    corpus = build_corpus(
        [_record()],
        source_content_sha256=source_content_sha256(b"source-bytes"),
        parser_version="docling-parse==5.11.0",
        tool_version="0.1.0",
    )
    a = tmp_path / "a.json"
    b = tmp_path / "b.json"
    write_corpus(corpus, a)
    write_corpus(corpus, b)
    assert a.read_bytes() == b.read_bytes()
    assert a.read_bytes().endswith(b"}\n")


def test_write_corpus_atomic_leaves_no_temp(tmp_path: Path) -> None:
    corpus = build_corpus(
        [_record()],
        source_content_sha256="0" * 64,
        parser_version="v",
        tool_version="0.1.0",
    )
    out = tmp_path / "out.json"
    write_corpus(corpus, out)
    leftovers = [p.name for p in tmp_path.iterdir() if p.name != "out.json"]
    assert leftovers == []
