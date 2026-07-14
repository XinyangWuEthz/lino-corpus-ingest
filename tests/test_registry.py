from pathlib import Path

import pytest

from lino_corpus_ingest import (
    HtmlSitemapSource,
    PdfSource,
    load_sources,
)


def test_load_sources_parses_entries(tmp_path: Path) -> None:
    registry_file = tmp_path / "sources.toml"
    registry_file.write_text(
        "\n".join(
            [
                "[[source]]",
                'format = "html_sitemap"',
                'source_id_prefix = "sprpages-"',
                'title_prefix = "SPR Pages"',
                'source_type = "external_reference"',
                'product_scope = "science"',
                "authority_tier = 4",
                'base_url = "https://www.sprpages.nl"',
                'sitemap_url = "https://www.sprpages.nl/sitemap"',
                'license = "permission"',
                "",
                "[[source]]",
                'format = "pdf"',
                'source_id_prefix = "kinetics-guide-"',
                'title_prefix = "Scientific references"',
                'source_type = "scientific_paper"',
                'product_scope = "science"',
                "authority_tier = 3",
                'document_title = "Kinetic Analysis Guide"',
                'url = "https://example.com/kinetic-analysis-guide.pdf"',
                'license = "open access"',
                "",
                "[[source]]",
                'format = "pdf"',
                'source_id_prefix = "local-guide-"',
                'title_prefix = "Local references"',
                'source_type = "scientific_paper"',
                'product_scope = "science"',
                "authority_tier = 3",
                'document_title = "Downloaded Guide"',
                'path = "source_files/downloaded-guide.pdf"',
                'citation_url = "https://example.com/downloaded-guide.pdf"',
                'license = "internal use"',
            ]
        ),
        encoding="utf-8",
    )

    entries = load_sources(registry_file)

    assert entries == (
        HtmlSitemapSource(
            source_id_prefix="sprpages-",
            title_prefix="SPR Pages",
            source_type="external_reference",
            product_scope="science",
            authority_tier=4,
            base_url="https://www.sprpages.nl",
            sitemap_url="https://www.sprpages.nl/sitemap",
            license="permission",
        ),
        PdfSource(
            source_id_prefix="kinetics-guide-",
            title_prefix="Scientific references",
            source_type="scientific_paper",
            product_scope="science",
            authority_tier=3,
            document_title="Kinetic Analysis Guide",
            url="https://example.com/kinetic-analysis-guide.pdf",
            path=None,
            license="open access",
        ),
        PdfSource(
            source_id_prefix="local-guide-",
            title_prefix="Local references",
            source_type="scientific_paper",
            product_scope="science",
            authority_tier=3,
            document_title="Downloaded Guide",
            url="https://example.com/downloaded-guide.pdf",
            path=(tmp_path / "source_files" / "downloaded-guide.pdf").resolve(),
            license="internal use",
        ),
    )


def test_load_sources_rejects_bool_authority_tier(tmp_path: Path) -> None:
    registry_file = tmp_path / "sources.toml"
    registry_file.write_text(
        "\n".join(
            [
                "[[source]]",
                'format = "html_sitemap"',
                'source_id_prefix = "x-"',
                'title_prefix = "X"',
                'source_type = "external_reference"',
                'product_scope = "science"',
                "authority_tier = true",
                'base_url = "https://x"',
                'sitemap_url = "https://x/s"',
                'license = "y"',
            ]
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match=r"authority_tier|integer"):
        load_sources(registry_file)


def test_load_sources_rejects_unknown_source_type(tmp_path: Path) -> None:
    registry_file = tmp_path / "sources.toml"
    registry_file.write_text(
        "\n".join(
            [
                "[[source]]",
                'format = "html_sitemap"',
                'source_id_prefix = "x-"',
                'title_prefix = "X"',
                'source_type = "not_a_type"',
                'product_scope = "science"',
                "authority_tier = 4",
                'base_url = "https://x"',
                'sitemap_url = "https://x/s"',
                'license = "y"',
            ]
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="source_type"):
        load_sources(registry_file)


def test_load_sources_rejects_unknown_format(tmp_path: Path) -> None:
    registry_file = tmp_path / "sources.toml"
    registry_file.write_text(
        "\n".join(
            [
                "[[source]]",
                'format = "epub"',
                'source_id_prefix = "x-"',
                'title_prefix = "X"',
                'source_type = "external_reference"',
                'product_scope = "science"',
                "authority_tier = 4",
                'url = "https://x/book.epub"',
                'license = "y"',
            ]
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="format"):
        load_sources(registry_file)


@pytest.mark.parametrize("local_path", ["/tmp/guide.pdf", "../guide.pdf"])
def test_load_sources_rejects_unsafe_local_pdf_path(
    tmp_path: Path, local_path: str
) -> None:
    registry_file = tmp_path / "sources.toml"
    registry_file.write_text(
        "\n".join(
            [
                "[[source]]",
                'format = "pdf"',
                'source_id_prefix = "local-"',
                'title_prefix = "Local"',
                'source_type = "scientific_paper"',
                'product_scope = "science"',
                "authority_tier = 3",
                'document_title = "Local Guide"',
                f'path = "{local_path}"',
                'license = "internal"',
            ]
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match=r"relative|outside"):
        load_sources(registry_file)
