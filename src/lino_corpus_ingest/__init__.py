"""lino-corpus-ingest: standalone Lino documentation-assistant corpus ingestion.

Extracts HTML sitemaps and PDFs into the versioned corpus JSON contract that
Lino's documentation-assistant loader consumes.
"""

__version__ = "0.1.0"

from .adapters import FetchedPdf, fetch_pdf, parse_sitemap_links
from .boilerplate import drop_boilerplate
from .chunker import chunk_page, slugify
from .corpus_schema import (
    CORPUS_JSON_SCHEMA,
    CorpusValidationError,
    validate_corpus,
)
from .html_extract import extract_sections
from .models import CORPUS_FORMAT_VERSION, Chunk, DocumentSection
from .pdf_extract import PARSER_VERSION, extract_pdf_sections
from .producer import (
    FetchedPage,
    build_external_records,
    build_pdf_records,
    fetch_pages,
)
from .records import chunk_to_record
from .registry import (
    HtmlSitemapSource,
    PdfSource,
    Source,
    load_source_registry,
    load_sources,
)
from .writer import Corpus, build_corpus, source_content_sha256, write_corpus

__all__ = [
    "CORPUS_FORMAT_VERSION",
    "CORPUS_JSON_SCHEMA",
    "PARSER_VERSION",
    "Chunk",
    "Corpus",
    "CorpusValidationError",
    "DocumentSection",
    "FetchedPage",
    "FetchedPdf",
    "HtmlSitemapSource",
    "PdfSource",
    "Source",
    "__version__",
    "build_corpus",
    "build_external_records",
    "build_pdf_records",
    "chunk_page",
    "chunk_to_record",
    "drop_boilerplate",
    "extract_pdf_sections",
    "extract_sections",
    "fetch_pages",
    "fetch_pdf",
    "load_source_registry",
    "load_sources",
    "parse_sitemap_links",
    "slugify",
    "source_content_sha256",
    "validate_corpus",
    "write_corpus",
]
