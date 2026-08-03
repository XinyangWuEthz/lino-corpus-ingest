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
    BLOCK_RENDERER_VERSION,
    PARSER_VERSION,
    HtmlSitemapSource,
    PdfSource,
    ShopifyCollectionSource,
    __version__,
    build_corpus,
    build_external_records,
    build_pdf_records,
    build_shopify_records,
    fetch_pages,
    fetch_pdf,
    fetch_shopify_collection,
    shopify_source_bytes,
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


_SHOPIFY_ENTRY = ShopifyCollectionSource(
    source_id_prefix="lino-shop-consumables-",
    title_prefix="Lino Biotech Consumables",
    source_type="lino_docs",
    product_scope="product",
    authority_tier=1,
    license="first-party",
    source_technology="lino_focal_molography",
    applicable_technologies=("lino_focal_molography",),
    claim_types=("general",),
    transferability="focal_validated",
    base_url="https://shop.lino-biotech.com",
    collection_handle="consumables",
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

    # Imported lazily so this generator does not depend on test-module import
    # order; the responder serves the committed shopify fixtures.
    from test_shopify_cli import shopify_responder

    with httpx.Client(
        transport=httpx.MockTransport(shopify_responder()), follow_redirects=True
    ) as client:
        collection = fetch_shopify_collection(_SHOPIFY_ENTRY, client)
    shopify_corpus = build_corpus(
        list(build_shopify_records(collection, _SHOPIFY_ENTRY)),
        source_content_sha256=source_content_sha256(shopify_source_bytes(collection)),
        parser_version=f"html-blocks=={BLOCK_RENDERER_VERSION}",
        tool_version=__version__,
    )
    write_corpus(shopify_corpus, GOLDEN / "lino-shop-consumables.json")

    print("Regenerated goldens in", GOLDEN)


if __name__ == "__main__":
    main()
