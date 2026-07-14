"""Regenerate committed golden corpus files.

Run manually after an intentional change to the pipeline output:

    uv run python tests/_generate_goldens.py

Produces byte-identical output to the CLI: sitemap golden is built from the
sample fixtures served over a MockTransport, PDF golden from the synthetic
kinetic-guide.pdf fixture.
"""

from pathlib import Path

import httpx

from lino_corpus_ingest import (
    PARSER_VERSION,
    HtmlSitemapSource,
    PdfSource,
    __version__,
    build_corpus,
    build_external_records,
    build_pdf_records,
    fetch_pages,
    fetch_pdf,
    source_content_sha256,
    write_corpus,
)

FIXTURES = Path(__file__).parent / "fixtures"
GOLDEN = Path(__file__).parent / "golden"

_SITEMAP_URL = "https://www.sprpages.nl/sitemap"
_BASE_URL = "https://www.sprpages.nl"

_SITEMAP_ENTRY = HtmlSitemapSource(
    source_id_prefix="sprpages-",
    title_prefix="SPR Pages",
    source_type="external_reference",
    product_scope="science",
    authority_tier=4,
    base_url=_BASE_URL,
    sitemap_url=_SITEMAP_URL,
    license="permission",
)

_PDF_ENTRY = PdfSource(
    source_id_prefix="kinetics-guide-",
    title_prefix="Scientific references",
    source_type="scientific_paper",
    product_scope="science",
    authority_tier=3,
    document_title="Kinetic Analysis Guide",
    url="https://example.com/kinetic-guide.pdf",
    path=None,
    license="open access",
)


def _sitemap_client() -> httpx.Client:
    sitemap_html = (FIXTURES / "sample-sitemap.html").read_text(encoding="utf-8")
    page_html = (FIXTURES / "sample-page.html").read_text(encoding="utf-8")

    def respond(request: httpx.Request) -> httpx.Response:
        if str(request.url) == _SITEMAP_URL:
            return httpx.Response(200, text=sitemap_html)
        return httpx.Response(200, text=page_html)

    return httpx.Client(transport=httpx.MockTransport(respond))


def main() -> None:
    GOLDEN.mkdir(parents=True, exist_ok=True)

    with _sitemap_client() as client:
        pages = fetch_pages(_SITEMAP_ENTRY, client)
    records = build_external_records(pages, _SITEMAP_ENTRY)
    source_bytes = b"".join(page.html.encode("utf-8") for page in pages)
    corpus = build_corpus(
        list(records),
        source_content_sha256=source_content_sha256(source_bytes),
        parser_version=PARSER_VERSION,
        tool_version=__version__,
    )
    write_corpus(corpus, GOLDEN / "sprpages.json")

    with httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, content=(FIXTURES / "kinetic-guide.pdf").read_bytes()
            )
        )
    ) as client:
        pdf = fetch_pdf(_PDF_ENTRY, client)
    pdf_records = build_pdf_records(pdf, _PDF_ENTRY)
    pdf_corpus = build_corpus(
        list(pdf_records),
        source_content_sha256=source_content_sha256(pdf.content),
        parser_version=PARSER_VERSION,
        tool_version=__version__,
    )
    write_corpus(pdf_corpus, GOLDEN / "kinetics-guide.json")

    print("Regenerated goldens in", GOLDEN)


if __name__ == "__main__":
    main()
