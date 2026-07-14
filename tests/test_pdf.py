import json
import re
from pathlib import Path

import httpx
import pytest

pytest.importorskip("docling_parse")

from lino_corpus_ingest import (
    PARSER_VERSION,
    Corpus,
    FetchedPdf,
    PdfSource,
    __version__,
    build_corpus,
    build_pdf_records,
    extract_pdf_sections,
    fetch_pdf,
    source_content_sha256,
    validate_corpus,
    write_corpus,
)

_FIXTURE = Path(__file__).parent / "fixtures" / "kinetic-guide.pdf"
_ENTRY = PdfSource(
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


def test_extract_pdf_sections_preserves_page_boundaries() -> None:
    sections = extract_pdf_sections(_FIXTURE.read_bytes())

    assert [section.page_number for section in sections] == [1, 2]
    assert sections[0].heading_text == "Kinetic Analysis Guide"
    assert "Association measures" in sections[0].text
    assert sections[1].heading_text == "Dissociation kinetics"
    assert "equilibrium affinity" in sections[1].text


def test_build_pdf_records_adds_page_links_and_citations() -> None:
    fetched = FetchedPdf(
        path=_ENTRY.url,
        url=_ENTRY.url,
        title=_ENTRY.document_title,
        content=_FIXTURE.read_bytes(),
    )

    records = build_pdf_records(fetched, _ENTRY)

    page_two = next(
        record for record in records if str(record["url"]).endswith("#page=2")
    )
    assert re.fullmatch(r"[A-Za-z0-9_-]+", str(page_two["source_id"]))
    assert "page-2" in str(page_two["source_id"])
    assert page_two["citation"] == (
        "Scientific references — Kinetic Analysis Guide › Dissociation kinetics, "  # noqa: RUF001
        "p. 2 (example.com)"
    )
    assert page_two["breadcrumbs"] == [
        "Scientific references",
        "Kinetic Analysis Guide",
        "Dissociation kinetics",
        "p. 2",
    ]


def test_fetch_pdf_downloads_binary_content() -> None:
    content = _FIXTURE.read_bytes()

    def respond(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == _ENTRY.url
        return httpx.Response(
            200,
            headers={"content-type": "application/pdf"},
            content=content,
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        fetched = fetch_pdf(_ENTRY, client)

    assert fetched.content == content
    assert fetched.title == "Kinetic Analysis Guide"


def test_fetch_pdf_rejects_non_pdf_response() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>not a pdf</html>")

    with (
        httpx.Client(transport=httpx.MockTransport(respond)) as client,
        pytest.raises(ValueError, match="valid PDF"),
    ):
        fetch_pdf(_ENTRY, client)


def test_fetch_pdf_reads_local_file_without_network() -> None:
    entry = PdfSource(
        source_id_prefix="local-guide-",
        title_prefix="Local references",
        source_type="scientific_paper",
        product_scope="science",
        authority_tier=3,
        document_title="Kinetic Analysis Guide",
        url="https://example.com/original-guide.pdf",
        path=_FIXTURE,
        license="internal use",
    )

    def reject_network(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"unexpected network request: {request.url}")

    with httpx.Client(transport=httpx.MockTransport(reject_network)) as client:
        fetched = fetch_pdf(entry, client)

    assert fetched.content == _FIXTURE.read_bytes()
    assert fetched.path == "local-pdf:local-guide"
    assert fetched.url == "https://example.com/original-guide.pdf"


def test_local_pdf_without_citation_url_builds_non_linked_records() -> None:
    entry = PdfSource(
        source_id_prefix="local-guide-",
        title_prefix="Local references",
        source_type="scientific_paper",
        product_scope="science",
        authority_tier=3,
        document_title="Kinetic Analysis Guide",
        url="",
        path=_FIXTURE,
        license="internal use",
    )
    fetched = FetchedPdf(
        path="local-pdf:local-guide",
        url="",
        title=entry.document_title,
        content=_FIXTURE.read_bytes(),
    )

    records = build_pdf_records(fetched, entry)

    page_two = next(
        record for record in records if str(record["path"]).endswith("#page=2")
    )
    assert page_two["path"] == "local-pdf:local-guide#page=2"
    assert page_two["url"] == ""
    assert str(page_two["citation"]).endswith("p. 2 (local PDF)")


def _pdf_corpus() -> Corpus:
    content = _FIXTURE.read_bytes()
    fetched = FetchedPdf(
        path=_ENTRY.url,
        url=_ENTRY.url,
        title=_ENTRY.document_title,
        content=content,
    )
    records = build_pdf_records(fetched, _ENTRY)
    return build_corpus(
        list(records),
        source_content_sha256=source_content_sha256(content),
        parser_version=PARSER_VERSION,
        tool_version=__version__,
    )


def test_pdf_corpus_matches_golden() -> None:
    golden = Path(__file__).parent / "golden" / "kinetics-guide.json"
    expected = json.loads(golden.read_text(encoding="utf-8"))
    assert _pdf_corpus() == expected


def test_pdf_corpus_write_is_byte_identical_to_golden(tmp_path: Path) -> None:
    golden = Path(__file__).parent / "golden" / "kinetics-guide.json"
    out = tmp_path / "kinetics-guide.json"
    write_corpus(_pdf_corpus(), out)
    assert out.read_bytes() == golden.read_bytes()


def test_pdf_corpus_validates() -> None:
    validate_corpus(_pdf_corpus())
