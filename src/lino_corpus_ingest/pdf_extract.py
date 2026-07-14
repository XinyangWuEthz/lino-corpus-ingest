"""PDF -> DocumentSection extraction via ``docling_parse``.

One section per page, ``page_number`` set. Ported verbatim from
``_ingest/_pdf_sections.py`` — output must be identical for identical input.

``PARSER_VERSION`` records the installed ``docling-parse`` version so that a
corpus can be traced back to the exact parser that produced it.
"""

import re
import unicodedata
from importlib.metadata import version
from io import BytesIO
from typing import Protocol, cast

from docling_core.types.doc.page import (
    SegmentedPdfPage,  # pyright: ignore[reportMissingTypeStubs]
)
from docling_parse.pdf_parser import (
    DoclingPdfParser,  # pyright: ignore[reportMissingTypeStubs]
)

from .models import DocumentSection

PARSER_VERSION = f"docling-parse=={version('docling-parse')}"

_SLUG_PATTERN = re.compile(r"[a-z0-9]+")


class _ParsedPdf(Protocol):
    def number_of_pages(self) -> int: ...

    def get_page(self, page_number: int) -> SegmentedPdfPage: ...

    def unload(self) -> None: ...


def extract_pdf_sections(content: bytes) -> tuple[DocumentSection, ...]:
    """Extract one searchable section per PDF page without remote model downloads."""
    parser = DoclingPdfParser(loglevel="fatal")
    document = cast(_ParsedPdf, parser.load(path_or_stream=BytesIO(content)))

    sections: list[DocumentSection] = []
    try:
        for page_number in range(1, document.number_of_pages() + 1):
            page = document.get_page(page_number)
            lines = tuple(
                normalized
                for cell in page.textline_cells
                if (normalized := _normalize(cell.text))
            )
            if not lines:
                continue
            heading = lines[0]
            body_lines = lines[1:] if len(lines) > 1 else lines
            heading_slug = "-".join(_SLUG_PATTERN.findall(heading.lower()))
            sections.append(
                DocumentSection(
                    heading_level=1 if page_number == 1 else 2,
                    heading_text=heading,
                    anchor_id=f"page-{page_number}-{heading_slug}".rstrip("-"),
                    page_number=page_number,
                    text=" ".join(body_lines),
                )
            )
    finally:
        document.unload()

    if not sections:
        raise ValueError(
            "PDF contains no extractable text; "
            "scanned PDFs require OCR before ingestion"
        )
    return tuple(sections)


def _normalize(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text)
    return " ".join(normalized.split())
