"""Schema coverage for the Lino taxonomy fields and the new source types.

The taxonomy fields are additive and optional: corpus files written before they
existed stay valid, so ``CORPUS_FORMAT_VERSION`` does not move.
"""

import pytest

from lino_corpus_ingest import (
    CORPUS_FORMAT_VERSION,
    CORPUS_JSON_SCHEMA,
    CorpusValidationError,
    validate_corpus,
)


def _document(**overrides: object) -> dict[str, object]:
    document: dict[str, object] = {
        "source_id": "lino-shop-consumables-product-15220392984951",
        "title": "Glass vials for MACS Sampler",
        "path": "https://shop.lino-biotech.com/products/glas-vials-for-macs-sampler",
        "url": "https://shop.lino-biotech.com/products/glas-vials-for-macs-sampler",
        "content": "Transparent glass vials for sample storage.",
        "citation": "Lino Biotech Consumables - Glass vials (shop.lino-biotech.com)",
        "breadcrumbs": ["Lino Biotech Consumables", "Consumables", "Glass vials"],
        "parent_title": "Consumables",
        "parent_path": "https://shop.lino-biotech.com/collections/consumables",
        "domain_tags": ["consumables", "vials"],
        "keywords": ["glass vials", "130-141-275"],
        "aliases": ["Glass vials for MACS Sampler"],
        "answer_types": ["reference"],
        "source_type": "lino_docs",
        "product_scope": "product",
        "authority_tier": 1,
        "source_technology": "lino_focal_molography",
        "applicable_technologies": ["lino_focal_molography"],
        "claim_types": ["general"],
        "transferability": "focal_validated",
    }
    document.update(overrides)
    return document


def _corpus(document: dict[str, object]) -> dict[str, object]:
    return {
        "version": CORPUS_FORMAT_VERSION,
        "meta": {
            "corpus_format_version": CORPUS_FORMAT_VERSION,
            "tool_version": "0.2.0",
            "parser_version": "html-blocks-1",
            "source_content_sha256": "0" * 64,
            "document_count": 1,
        },
        "documents": [document],
    }


def test_corpus_format_version_stays_one() -> None:
    assert CORPUS_FORMAT_VERSION == 1


def test_shopify_style_document_validates() -> None:
    validate_corpus(_corpus(_document()))


@pytest.mark.parametrize("source_type", ["lino_docs", "code_fact"])
def test_new_source_types_are_accepted(source_type: str) -> None:
    validate_corpus(_corpus(_document(source_type=source_type)))


def test_taxonomy_fields_are_optional() -> None:
    document = _document()
    for key in (
        "source_technology",
        "applicable_technologies",
        "claim_types",
        "transferability",
    ):
        del document[key]
    validate_corpus(_corpus(document))


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("source_technology", "not_a_technology"),
        ("applicable_technologies", ["not_a_technology"]),
        ("claim_types", ["not_a_claim"]),
        ("transferability", "maybe"),
    ],
)
def test_taxonomy_enums_are_enforced(key: str, value: object) -> None:
    with pytest.raises(CorpusValidationError):
        validate_corpus(_corpus(_document(**{key: value})))


def test_schema_declares_taxonomy_properties_as_optional() -> None:
    documents = CORPUS_JSON_SCHEMA["properties"]["documents"]
    properties = documents["items"]["properties"]
    required = documents["items"]["required"]
    for key in (
        "source_technology",
        "applicable_technologies",
        "claim_types",
        "transferability",
    ):
        assert key in properties
        assert key not in required


def test_schema_source_type_enum_matches_lino_accepted_types() -> None:
    documents = CORPUS_JSON_SCHEMA["properties"]["documents"]
    enum = documents["items"]["properties"]["source_type"]["enum"]
    assert set(enum) == {
        "lino_docs",
        "code_fact",
        "scientific_paper",
        "vendor_doc",
        "glossary",
        "external_reference",
    }
