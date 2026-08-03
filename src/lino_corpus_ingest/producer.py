"""Record producers: fetched sources -> Lino corpus records.

Ties together the extract, chunk, record, and boilerplate stages. Ported from
``_ingest/_producer.py`` and ``_ingest/_fetch.py``:

- ``fetch_pages`` fetches the sitemap + every linked page (HTML sitemap source).
- ``build_external_records`` chunks HTML pages, de-duplicates by source_id, and
  drops boilerplate.
- ``build_pdf_records`` chunks a fetched PDF, de-duplicating by source_id.

The concatenated fetched bytes are also exposed so the writer can compute a
deterministic ``source_content_sha256``.
"""

import logging
from dataclasses import dataclass

import httpx

from .adapters.pdf import FetchedPdf, fetch_pdf
from .adapters.shopify import ShopifyCollection, fetch_shopify_collection
from .adapters.spr_osmap import parse_sitemap_links
from .boilerplate import drop_boilerplate
from .chunker import chunk_page
from .html_extract import extract_sections
from .pdf_extract import extract_pdf_sections
from .records import chunk_to_record
from .registry import HtmlSitemapSource, PdfSource
from .shopify_records import build_shopify_records, shopify_source_bytes

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FetchedPage:
    url: str
    title: str
    html: str


def _page_title(html: str, fallback: str) -> str:
    for section in extract_sections(html):
        if section.heading_level == 1 and section.heading_text:
            return section.heading_text
    return fallback


def fetch_pages(
    entry: HtmlSitemapSource, client: httpx.Client
) -> tuple[FetchedPage, ...]:
    sitemap = client.get(entry.sitemap_url)
    sitemap.raise_for_status()
    links = parse_sitemap_links(sitemap.text, entry.base_url)
    pages: list[FetchedPage] = []
    for link in links:
        response = client.get(link)
        response.raise_for_status()
        html = response.text
        pages.append(FetchedPage(url=link, title=_page_title(html, link), html=html))
        logger.info("Fetched %s (%d bytes)", link, len(html))
    return tuple(pages)


def build_external_records(
    pages: tuple[FetchedPage, ...], entry: HtmlSitemapSource
) -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    seen: set[str] = set()
    for page in pages:
        sections = extract_sections(page.html)
        for chunk in chunk_page(
            sections,
            page_path=page.url,
            page_url=page.url,
            page_title=page.title,
            entry=entry,
        ):
            if chunk.source_id in seen:
                continue
            seen.add(chunk.source_id)
            records.append(chunk_to_record(chunk, entry))

    return drop_boilerplate(tuple(records))


def build_pdf_records(
    pdf: FetchedPdf, entry: PdfSource
) -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    seen: set[str] = set()
    for chunk in chunk_page(
        extract_pdf_sections(pdf.content),
        page_path=pdf.path,
        page_url=pdf.url,
        page_title=pdf.title,
        entry=entry,
    ):
        if chunk.source_id in seen:
            continue
        seen.add(chunk.source_id)
        records.append(chunk_to_record(chunk, entry))
    return tuple(records)


__all__ = [
    "FetchedPage",
    "FetchedPdf",
    "ShopifyCollection",
    "build_external_records",
    "build_pdf_records",
    "build_shopify_records",
    "fetch_pages",
    "fetch_pdf",
    "fetch_shopify_collection",
    "shopify_source_bytes",
]
