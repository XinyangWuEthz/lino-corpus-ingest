"""Source-format adapters.

Each adapter knows how to turn one source *format* into fetched content:

- ``spr_osmap`` — Joomla ``com_osmap`` HTML sitemap link scoping.
- ``pdf`` — remote/local PDF fetch with ``%PDF-`` magic-byte validation.
"""

from .pdf import FetchedPdf, fetch_pdf
from .spr_osmap import parse_sitemap_links

__all__ = ["FetchedPdf", "fetch_pdf", "parse_sitemap_links"]
