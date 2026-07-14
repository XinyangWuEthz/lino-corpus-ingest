"""Source registry: base entry + HtmlSitemapSource + PdfSource + loader.

Ported faithfully from ``_ingest/_registry.py``. ``load_sources`` is the
public entry point (formerly ``load_source_registry``); it is re-exported
under both names for compatibility with the ported tests.

The allowed ``source_type`` / ``product_scope`` sets are exposed so that
``corpus_schema`` can enforce the same enums.
"""

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

ALLOWED_SOURCE_TYPES = frozenset(
    {"external_reference", "scientific_paper", "vendor_doc", "glossary"}
)
ALLOWED_PRODUCT_SCOPES = frozenset(
    {"product", "science", "experiment_design", "mixed", "unknown"}
)


@dataclass(frozen=True)
class Source:
    source_id_prefix: str
    title_prefix: str
    source_type: str
    product_scope: str
    authority_tier: int
    license: str


@dataclass(frozen=True)
class HtmlSitemapSource(Source):
    base_url: str
    sitemap_url: str


@dataclass(frozen=True)
class PdfSource(Source):
    document_title: str
    url: str
    path: Path | None


def load_sources(path: Path) -> tuple[Source, ...]:
    data = cast(Mapping[str, object], tomllib.loads(path.read_text(encoding="utf-8")))
    sources = data.get("source")
    if not isinstance(sources, list):
        raise ValueError(f"Source registry {path} has no [[source]] entries")
    entries = cast(list[object], sources)
    return tuple(_entry_from_mapping(entry, path) for entry in entries)


# Compatibility alias matching the mono-repo public name.
load_source_registry = load_sources


def _entry_from_mapping(value: object, path: Path) -> Source:
    if not isinstance(value, dict):
        raise ValueError(f"Invalid [[source]] entry in {path}")
    entry = cast(Mapping[str, object], value)
    source_type = _required_str(entry, "source_type", path)
    if source_type not in ALLOWED_SOURCE_TYPES:
        raise ValueError(f"Unsupported source_type {source_type!r} in {path}")
    product_scope = _required_str(entry, "product_scope", path)
    if product_scope not in ALLOWED_PRODUCT_SCOPES:
        raise ValueError(f"Unsupported product_scope {product_scope!r} in {path}")
    source_format = _required_str(entry, "format", path)
    if source_format == "html_sitemap":
        return HtmlSitemapSource(
            source_id_prefix=_required_str(entry, "source_id_prefix", path),
            title_prefix=_required_str(entry, "title_prefix", path),
            source_type=source_type,
            product_scope=product_scope,
            authority_tier=_required_int(entry, "authority_tier", path),
            license=_required_str(entry, "license", path),
            base_url=_required_str(entry, "base_url", path),
            sitemap_url=_required_str(entry, "sitemap_url", path),
        )
    if source_format == "pdf":
        remote_url = _optional_str(entry, "url", path)
        local_path = _optional_str(entry, "path", path)
        citation_url = _optional_str(entry, "citation_url", path)
        if remote_url and local_path:
            raise ValueError(
                f"PDF source in {path} must define either url or path, not both"
            )
        if local_path:
            resolved_path = _resolve_local_path(local_path, path)
            source_url = citation_url
        else:
            if citation_url:
                raise ValueError(
                    f"PDF source in {path} can only use citation_url with path"
                )
            if not remote_url:
                raise ValueError(f"PDF source in {path} must define url or path")
            resolved_path = None
            source_url = remote_url
        return PdfSource(
            source_id_prefix=_required_str(entry, "source_id_prefix", path),
            title_prefix=_required_str(entry, "title_prefix", path),
            source_type=source_type,
            product_scope=product_scope,
            authority_tier=_required_int(entry, "authority_tier", path),
            license=_required_str(entry, "license", path),
            document_title=_required_str(entry, "document_title", path),
            url=source_url,
            path=resolved_path,
        )
    raise ValueError(f"Unsupported source format {source_format!r} in {path}")


def _required_str(entry: Mapping[str, object], key: str, path: Path) -> str:
    value = entry.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Source registry {path} entry missing {key}")
    return value


def _required_int(entry: Mapping[str, object], key: str, path: Path) -> int:
    value = entry.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"Source registry {path} entry {key} must be an integer")
    return value


def _optional_str(entry: Mapping[str, object], key: str, path: Path) -> str:
    value = entry.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"Source registry {path} entry {key} must be a string")
    return value.strip()


def _resolve_local_path(value: str, registry_path: Path) -> Path:
    relative_path = Path(value)
    if relative_path.is_absolute():
        raise ValueError(f"Local PDF path in {registry_path} must be relative")
    registry_dir = registry_path.parent.resolve()
    resolved_path = (registry_dir / relative_path).resolve()
    if not resolved_path.is_relative_to(registry_dir):
        raise ValueError(
            f"Local PDF path in {registry_path} points outside its directory"
        )
    return resolved_path
