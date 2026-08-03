"""lino-corpus-ingest: standalone Lino documentation-assistant corpus ingestion.

Extracts HTML sitemaps, PDFs and Shopify collections into the versioned corpus
JSON contract that Lino's documentation-assistant loader consumes.
"""

__version__ = "0.2.0"

from .adapters import FetchedPdf, fetch_pdf, parse_sitemap_links
from .boilerplate import drop_boilerplate
from .chunker import chunk_page, slugify
from .corpus_schema import (
    CORPUS_JSON_SCHEMA,
    CorpusValidationError,
    validate_corpus,
)
from .html_blocks import BLOCK_RENDERER_VERSION, render_block_text
from .html_extract import extract_sections
from .models import CORPUS_FORMAT_VERSION, Chunk, DocumentSection
from .pdf_extract import PARSER_VERSION, extract_pdf_sections
from .producer import (
    FetchedPage,
    ShopifyCollection,
    build_external_records,
    build_pdf_records,
    build_shopify_records,
    fetch_pages,
    fetch_shopify_collection,
    shopify_source_bytes,
)
from .records import chunk_to_record, taxonomy_fields
from .registry import (
    HtmlSitemapSource,
    PdfSource,
    ShopifyCollectionSource,
    Source,
    load_source_registry,
    load_sources,
)
from .text_norm import normalize_inline
from .writer import Corpus, build_corpus, source_content_sha256, write_corpus

__all__ = [
    "BLOCK_RENDERER_VERSION",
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
    "ShopifyCollection",
    "ShopifyCollectionSource",
    "Source",
    "__version__",
    "build_corpus",
    "build_external_records",
    "build_pdf_records",
    "build_shopify_records",
    "chunk_page",
    "chunk_to_record",
    "drop_boilerplate",
    "extract_pdf_sections",
    "extract_sections",
    "fetch_pages",
    "fetch_pdf",
    "fetch_shopify_collection",
    "load_source_registry",
    "load_sources",
    "normalize_inline",
    "parse_sitemap_links",
    "render_block_text",
    "shopify_source_bytes",
    "slugify",
    "source_content_sha256",
    "taxonomy_fields",
    "validate_corpus",
    "write_corpus",
]
