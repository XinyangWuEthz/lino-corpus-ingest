"""Boilerplate-content detection and filtering.

Ported verbatim from ``_ingest/_producer.py``: records whose normalised
content appears on ``_BOILERPLATE_PAGE_THRESHOLD`` or more distinct pages are
treated as repeated site chrome (headers, footers, sidebars) and dropped.

Title-based dropping is intentionally NOT performed: sections with the same
title (e.g. "References") legitimately carry distinct content on each page.
"""

import logging
import re

logger = logging.getLogger(__name__)

# Records whose normalised content appears on this many or more distinct pages
# are considered boilerplate (repeated site chrome such as headers, footers,
# sidebars) and are dropped from the corpus.
_BOILERPLATE_PAGE_THRESHOLD = 5

_WHITESPACE = re.compile(r"\s+")
_DIGITS = re.compile(r"\d+")
# Matches a leading breadcrumb run of the form "back <anything> back " that
# SPR-Pages injects as a navigation prefix into section text.
_LEADING_BREADCRUMB = re.compile(r"^(?:back\b.*?\bback\b\s*)", re.IGNORECASE)

# Boilerplate keys are truncated to this many characters so that long chrome
# blocks (e.g. the SPR-Pages site-nav menu) that differ only in a page-specific
# suffix still collapse to a single key.  Genuine content (e.g. per-page
# bibliographies) varies within the first few sentences, well inside this limit.
_BOILERPLATE_KEY_MAX_CHARS = 500


def _boilerplate_key(text: str) -> str:
    """Return a normalised key used ONLY for boilerplate detection.

    Steps:

    1. Strip a leading breadcrumb run ``back … back`` (SPR-Pages nav prefix
       that varies only by the current page name).
    2. Remove all digit sequences (collapses footer date variations such as
       "Last Updated: 15 January 2023").
    3. Lowercase + collapse whitespace.
    4. Truncate to ``_BOILERPLATE_KEY_MAX_CHARS`` characters so that chrome
       blocks that share a long common prefix but differ in a page-specific
       tail (e.g. the SPR-Pages site-nav appends the current subsection menu
       at the end) still collapse to one key.

    This makes near-identical chrome collapse to one key while genuinely
    distinct content (e.g. per-page bibliographies with different author names
    and publication titles) stays distinct: bibliography text varies from the
    very first characters, long before the truncation point.
    """
    stripped = _LEADING_BREADCRUMB.sub("", text, count=1)
    no_digits = _DIGITS.sub("", stripped)
    full = _WHITESPACE.sub(" ", no_digits.lower()).strip()
    return full[:_BOILERPLATE_KEY_MAX_CHARS]


def drop_boilerplate(
    records: tuple[dict[str, object], ...],
) -> tuple[dict[str, object], ...]:
    """Drop records whose content is repeated site chrome across many pages.

    Sections whose normalised content appears on >= threshold distinct
    parent_path pages are repeated site chrome (headers, footers, sidebars)
    and are removed.  We key on the boilerplate_key (which strips breadcrumb
    prefixes and digit sequences) so that near-identical chrome collapses to
    one key while genuinely distinct content — e.g. per-page bibliographies
    with unique author/title text — stays distinct.

    Title-based dropping is intentionally NOT performed: sections with the
    same title (e.g. "References") legitimately carry distinct content on
    each page and must not be removed.
    """
    content_to_pages: dict[str, set[str]] = {}
    for record in records:
        key = _boilerplate_key(str(record.get("content", "")))
        parent = str(record.get("parent_path", ""))
        content_to_pages.setdefault(key, set()).add(parent)

    boilerplate_content: frozenset[str] = frozenset(
        key
        for key, pages_set in content_to_pages.items()
        if len(pages_set) >= _BOILERPLATE_PAGE_THRESHOLD
    )
    if not boilerplate_content:
        return records

    before = len(records)
    kept = tuple(
        r
        for r in records
        if _boilerplate_key(str(r.get("content", ""))) not in boilerplate_content
    )
    logger.info(
        "Dropped %d boilerplate records (content repeated on >= %d pages)",
        before - len(kept),
        _BOILERPLATE_PAGE_THRESHOLD,
    )
    return kept
