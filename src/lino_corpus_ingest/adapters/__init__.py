"""Source-format adapters.

Each adapter knows how to turn one source *format* into fetched content:

- ``spr_osmap`` — Joomla ``com_osmap`` HTML sitemap link scoping.
- ``pdf`` — remote/local PDF fetch with ``%PDF-`` magic-byte validation.
- ``shopify`` — Shopify collection/product JSON fetch, validation and
  normalization onto a closed allowlist of content-bearing fields.
"""

from .pdf import FetchedPdf, fetch_pdf
from .shopify import ShopifyCollection, fetch_shopify_collection
from .spr_osmap import parse_sitemap_links

__all__ = [
    "FetchedPdf",
    "ShopifyCollection",
    "fetch_pdf",
    "fetch_shopify_collection",
    "parse_sitemap_links",
]
