"""PDF fetch adapter (remote download or local file read).

Ported verbatim from ``fetch_pdf`` in ``_ingest/_fetch.py``, including the
``%PDF-`` magic-byte validation that rejects HTML error pages served with a
200 status.
"""

import logging
from dataclasses import dataclass

import httpx

from ..registry import PdfSource

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FetchedPdf:
    path: str
    url: str
    title: str
    content: bytes


def fetch_pdf(entry: PdfSource, client: httpx.Client) -> FetchedPdf:
    if entry.path is None:
        response = client.get(entry.url)
        response.raise_for_status()
        content = response.content
        source_path = entry.url
        source_description = entry.url
    else:
        try:
            content = entry.path.read_bytes()
        except OSError as error:
            raise ValueError(f"Could not read local PDF {entry.path}") from error
        source_path = f"local-pdf:{entry.source_id_prefix.rstrip('-')}"
        source_description = str(entry.path)
    if not content.startswith(b"%PDF-"):
        raise ValueError(f"{source_description} did not contain a valid PDF")
    logger.info("Loaded %s (%d bytes)", source_description, len(content))
    return FetchedPdf(
        path=source_path,
        url=entry.url,
        title=entry.document_title,
        content=content,
    )
