"""JSON Schema (draft 2020-12) for the corpus JSON contract + validator.

The schema enforces the exact record shape Lino's corpus loader expects:
``version == 1``, a ``meta`` object, and a ``documents`` array whose items each
carry the required record fields with correct types. ``source_type`` and
``product_scope`` enums are pulled from the registry's allowed sets so schema
and loader can never drift.
"""

from typing import Any, cast

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from .models import CORPUS_FORMAT_VERSION
from .registry import (
    ALLOWED_CLAIM_TYPES,
    ALLOWED_PRODUCT_SCOPES,
    ALLOWED_SOURCE_TYPES,
    ALLOWED_TECHNOLOGIES,
    ALLOWED_TRANSFERABILITY,
)


class CorpusValidationError(ValueError):
    """Raised when a corpus object does not match the schema."""


_STRING = {"type": "string"}
_STRING_ARRAY = {"type": "array", "items": {"type": "string"}}

_DOCUMENT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": True,
    "required": [
        "source_id",
        "title",
        "path",
        "url",
        "content",
        "citation",
        "breadcrumbs",
        "parent_title",
        "parent_path",
        "domain_tags",
        "keywords",
        "aliases",
        "answer_types",
        "source_type",
        "product_scope",
        "authority_tier",
    ],
    "properties": {
        "source_id": {"type": "string", "minLength": 1},
        "title": _STRING,
        "path": _STRING,
        "url": _STRING,
        "content": _STRING,
        "citation": _STRING,
        "breadcrumbs": _STRING_ARRAY,
        "parent_title": _STRING,
        "parent_path": _STRING,
        "domain_tags": _STRING_ARRAY,
        "keywords": _STRING_ARRAY,
        "aliases": _STRING_ARRAY,
        "answer_types": _STRING_ARRAY,
        "source_type": {"type": "string", "enum": sorted(ALLOWED_SOURCE_TYPES)},
        "product_scope": {"type": "string", "enum": sorted(ALLOWED_PRODUCT_SCOPES)},
        "authority_tier": {"type": "integer"},
        # Lino taxonomy: optional and additive. A record that omits a key gets
        # Lino's own inference, so corpora written before these existed stay
        # valid and CORPUS_FORMAT_VERSION does not move.
        "source_technology": {
            "type": "string",
            "enum": sorted(ALLOWED_TECHNOLOGIES),
        },
        "applicable_technologies": {
            "type": "array",
            "items": {"type": "string", "enum": sorted(ALLOWED_TECHNOLOGIES)},
        },
        "claim_types": {
            "type": "array",
            "items": {"type": "string", "enum": sorted(ALLOWED_CLAIM_TYPES)},
        },
        "transferability": {
            "type": "string",
            "enum": sorted(ALLOWED_TRANSFERABILITY),
        },
    },
}

CORPUS_JSON_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://lino-biotech.example/schemas/corpus.schema.json",
    "title": "Lino documentation-assistant corpus",
    "type": "object",
    "additionalProperties": True,
    "required": ["version", "meta", "documents"],
    "properties": {
        "version": {"type": "integer", "const": CORPUS_FORMAT_VERSION},
        "meta": {
            "type": "object",
            "additionalProperties": True,
            "required": [
                "corpus_format_version",
                "tool_version",
                "parser_version",
                "source_content_sha256",
                "document_count",
            ],
            "properties": {
                "corpus_format_version": {
                    "type": "integer",
                    "const": CORPUS_FORMAT_VERSION,
                },
                "tool_version": _STRING,
                "parser_version": _STRING,
                "source_content_sha256": {
                    "type": "string",
                    "pattern": "^[0-9a-f]{64}$",
                },
                "document_count": {"type": "integer", "minimum": 0},
            },
        },
        "documents": {"type": "array", "items": _DOCUMENT_SCHEMA},
    },
}


def validate_corpus(obj: object) -> None:
    """Validate ``obj`` against the corpus schema.

    Raises ``CorpusValidationError`` collecting every schema violation. Does
    not return the object; a clean return means the corpus is valid.
    """
    validator = Draft202012Validator(CORPUS_JSON_SCHEMA)
    # jsonschema types its ``instance`` parameter as a concrete recursive JSON
    # union; a plain ``object`` (what a caller hands us) is validated fine at
    # runtime, so we cast to ``Any`` at this single library boundary rather
    # than reconstructing jsonschema's private JSON type.
    instance = cast(Any, obj)
    errors: list[ValidationError] = sorted(
        validator.iter_errors(instance),  # pyright: ignore[reportUnknownMemberType]
        key=lambda error: list(error.path),
    )
    if errors:
        messages = "; ".join(
            f"{'/'.join(str(part) for part in error.path) or '<root>'}: {error.message}"
            for error in errors
        )
        raise CorpusValidationError(messages)
