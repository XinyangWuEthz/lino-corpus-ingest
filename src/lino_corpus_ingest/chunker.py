"""Chunk assembly: sections -> citable Chunk objects.

Ported faithfully from ``_ingest/_chunker.py``:

- ``chunk_page`` turns page sections into ``Chunk`` objects, deriving
  ``#page=N`` path/url fragments and ``p. N`` citations for PDF sections and
  anchor-derived source IDs for HTML sections.
- ``slugify`` and the private body-splitting / domain-tag / source-label
  helpers are unchanged.

The boilerplate helpers that lived in ``_producer`` are in ``boilerplate.py``.
"""

import re
from urllib.parse import urlparse

from .models import Chunk, DocumentSection
from .registry import Source

_MAX_CHUNK_CHARS = 3200
_MIN_CHUNK_CHARS = 40
_SLUG_PATTERN = re.compile(r"[a-z0-9]+")
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+")


def slugify(text: str) -> str:
    return "-".join(_SLUG_PATTERN.findall(text.lower()))


def domain_tags(breadcrumbs: tuple[str, ...]) -> tuple[str, ...]:
    """Derive sorted domain tags from breadcrumbs, as HTML/PDF chunks do."""
    return _domain_tags(breadcrumbs)


def source_host(page_url: str) -> str:
    """Host used as the citation's source label."""
    return _host(page_url)


def chunk_page(
    sections: tuple[DocumentSection, ...],
    page_path: str,
    page_url: str,
    page_title: str,
    entry: Source,
) -> tuple[Chunk, ...]:
    page_slug = slugify(page_title) or slugify(page_path)
    chunks: list[Chunk] = []
    for section in sections:
        heading = section.heading_text or page_title
        breadcrumbs = _breadcrumbs(entry.title_prefix, page_title, heading, section)
        anchor = section.anchor_id or slugify(heading)
        # Derive the ID from the stable source anchor rather than the display
        # heading so source IDs and source-path fragments stay in lock-step.
        base_id = f"{entry.source_id_prefix}{page_slug}-{slugify(anchor)}".strip("-")
        page_location = (
            f", p. {section.page_number}" if section.page_number is not None else ""
        )
        path = (
            f"{page_path}#page={section.page_number}"
            if section.page_number is not None
            else (f"{page_path}#{anchor}" if anchor else page_path)
        )
        url = (
            f"{page_url}#page={section.page_number}"
            if page_url and section.page_number is not None
            else (f"{page_url}#{anchor}" if page_url and anchor else page_url)
        )
        for index, body in enumerate(_split_body(section.text)):
            if len(body) < _MIN_CHUNK_CHARS:
                continue
            suffix = "" if index == 0 else f"-{index + 1}"
            chunks.append(
                Chunk(
                    source_id=f"{base_id}{suffix}",
                    title=heading,
                    path=path,
                    url=url,
                    citation=(
                        f"{entry.title_prefix} — {page_title} › {heading}"  # noqa: RUF001
                        f"{page_location} ({_source_label(page_url)})"
                    ),
                    breadcrumbs=breadcrumbs,
                    parent_title=page_title,
                    parent_path=page_path,
                    domain_tags=_domain_tags(breadcrumbs),
                    content=body,
                )
            )
    return tuple(chunks)


def _split_body(text: str) -> tuple[str, ...]:
    if len(text) <= _MAX_CHUNK_CHARS:
        return (text,) if text else ()
    sentences = _SENTENCE_BOUNDARY.split(text)
    parts: list[str] = []
    current = ""
    for sentence in sentences:
        candidate = f"{current} {sentence}".strip()
        if len(candidate) > _MAX_CHUNK_CHARS and current:
            parts.append(current)
            current = sentence
        else:
            current = candidate
    if current:
        parts.append(current)
    return tuple(parts)


def _domain_tags(breadcrumbs: tuple[str, ...]) -> tuple[str, ...]:
    tags: set[str] = set()
    for crumb in breadcrumbs:
        for token in _SLUG_PATTERN.findall(crumb.lower()):
            if len(token) >= 3:
                tags.add(token)
    return tuple(sorted(tags))


def _host(base_url: str) -> str:
    return urlparse(base_url).netloc.removeprefix("www.")


def _source_label(page_url: str) -> str:
    return _host(page_url) if page_url else "local PDF"


def _breadcrumbs(
    title_prefix: str,
    page_title: str,
    heading: str,
    section: DocumentSection,
) -> tuple[str, ...]:
    values = [title_prefix, page_title, heading]
    if section.page_number is not None:
        values.append(f"p. {section.page_number}")
    result: list[str] = []
    for value in values:
        if not result or result[-1] != value:
            result.append(value)
    return tuple(result)
