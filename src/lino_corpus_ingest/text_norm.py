"""Shared inline text normalization.

``normalize_inline`` is the primitive both HTML renderers use: HTML-unescape,
Unicode NFKC, then collapse every whitespace run to a single space and strip.
It was ``html_extract._normalize``; moving it here gives the block renderer a
supported name to import without either renderer depending on the other.

Note it is deliberately NOT idempotent — it unescapes, so ``&amp;amp;`` becomes
``&amp;`` and a second pass would yield ``&``. Apply it exactly once per field.
"""

import unicodedata
from html import unescape


def normalize_inline(text: str) -> str:
    unescaped = unescape(text)
    normalized = unicodedata.normalize("NFKC", unescaped)
    return " ".join(normalized.split())
