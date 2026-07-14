import json
from pathlib import Path

import pytest

from lino_corpus_ingest import (
    CORPUS_JSON_SCHEMA,
    CorpusValidationError,
    validate_corpus,
)


def _valid_document() -> dict[str, object]:
    return {
        "source_id": "sprpages-kinetics-top",
        "title": "Kinetics",
        "path": "https://www.sprpages.nl/kinetics#top",
        "url": "https://www.sprpages.nl/kinetics#top",
        "content": "Binding over time.",
        "citation": "SPR Pages — Kinetics › Kinetics (sprpages.nl)",  # noqa: RUF001
        "breadcrumbs": ["SPR Pages", "Kinetics"],
        "parent_title": "Kinetics",
        "parent_path": "https://www.sprpages.nl/kinetics",
        "domain_tags": ["kinetics", "pages", "spr"],
        "keywords": [],
        "aliases": [],
        "answer_types": ["concept"],
        "source_type": "external_reference",
        "product_scope": "science",
        "authority_tier": 4,
    }


def _valid_corpus() -> dict[str, object]:
    return {
        "version": 1,
        "meta": {
            "corpus_format_version": 1,
            "tool_version": "0.1.0",
            "parser_version": "docling-parse==5.11.0",
            "source_content_sha256": "0" * 64,
            "document_count": 1,
        },
        "documents": [_valid_document()],
    }


def test_valid_corpus_passes() -> None:
    validate_corpus(_valid_corpus())


def test_schema_dict_is_exposed() -> None:
    assert CORPUS_JSON_SCHEMA["properties"]["version"]["const"] == 1


def test_wrong_version_fails() -> None:
    corpus = _valid_corpus()
    corpus["version"] = 2
    with pytest.raises(CorpusValidationError):
        validate_corpus(corpus)


def test_missing_document_field_fails() -> None:
    corpus = _valid_corpus()
    documents = corpus["documents"]
    assert isinstance(documents, list)
    del documents[0]["authority_tier"]
    with pytest.raises(CorpusValidationError):
        validate_corpus(corpus)


def test_bad_source_type_enum_fails() -> None:
    corpus = _valid_corpus()
    documents = corpus["documents"]
    assert isinstance(documents, list)
    documents[0]["source_type"] = "not_a_type"
    with pytest.raises(CorpusValidationError):
        validate_corpus(corpus)


def test_missing_meta_fails() -> None:
    corpus = _valid_corpus()
    del corpus["meta"]
    with pytest.raises(CorpusValidationError):
        validate_corpus(corpus)


def test_committed_schema_matches_module(tmp_path: Path) -> None:
    schema_path = Path(__file__).resolve().parents[1] / "corpus.schema.json"
    committed = json.loads(schema_path.read_text(encoding="utf-8"))
    assert committed == CORPUS_JSON_SCHEMA


def test_golden_files_validate() -> None:
    golden_dir = Path(__file__).parent / "golden"
    files = sorted(golden_dir.glob("*.json"))
    assert files, "no golden files found"
    for path in files:
        validate_corpus(json.loads(path.read_text(encoding="utf-8")))
