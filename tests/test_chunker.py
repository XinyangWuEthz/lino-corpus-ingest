import re

from lino_corpus_ingest import (
    DocumentSection,
    HtmlSitemapSource,
    chunk_page,
    chunk_to_record,
    slugify,
)

_ENTRY = HtmlSitemapSource(
    source_id_prefix="sprpages-",
    title_prefix="SPR Pages",
    source_type="external_reference",
    product_scope="science",
    authority_tier=4,
    base_url="https://www.sprpages.nl",
    sitemap_url="https://www.sprpages.nl/sitemap",
    license="permission",
)
_SECTIONS = (
    DocumentSection(
        heading_level=1,
        heading_text="Kinetics",
        anchor_id="top",
        page_number=None,
        text="Overview of surface plasmon resonance kinetic measurements and their analysis.",  # noqa: E501
    ),
    DocumentSection(
        heading_level=2,
        heading_text="The 1:1 interaction model",
        anchor_id="one-to-one",
        page_number=None,
        text="k_obs = k_on times C plus k_off describes the observed rate constant for a 1:1 binding interaction.",  # noqa: E501
    ),
)


def test_slugify() -> None:
    assert slugify("The 1:1 interaction model!") == "the-1-1-interaction-model"


def test_chunk_page_builds_citable_chunks() -> None:
    chunks = chunk_page(
        _SECTIONS,
        page_path="https://www.sprpages.nl/kinetics",
        page_url="https://www.sprpages.nl/kinetics",
        page_title="Kinetics",
        entry=_ENTRY,
    )

    model = next(c for c in chunks if c.url.endswith("#one-to-one"))
    assert model.source_id == "sprpages-kinetics-one-to-one"
    assert re.fullmatch(r"[A-Za-z0-9_-]+", model.source_id)  # citation-regex safe
    assert model.breadcrumbs == ("SPR Pages", "Kinetics", "The 1:1 interaction model")
    assert model.citation == (
        "SPR Pages — Kinetics › The 1:1 interaction model (sprpages.nl)"  # noqa: RUF001
    )
    assert model.parent_title == "Kinetics"
    assert "k_obs" in model.content


def test_chunk_to_record_matches_loader_shape() -> None:
    chunk = chunk_page(
        _SECTIONS,
        page_path="https://www.sprpages.nl/kinetics",
        page_url="https://www.sprpages.nl/kinetics",
        page_title="Kinetics",
        entry=_ENTRY,
    )[-1]

    record = chunk_to_record(chunk, _ENTRY)

    assert record["source_id"] == chunk.source_id
    assert record["path"] == chunk.url  # external: path == url
    assert record["url"] == chunk.url
    assert record["source_type"] == "external_reference"
    assert record["product_scope"] == "science"
    assert record["authority_tier"] == 4
    assert record["citation"] == chunk.citation
    assert record["breadcrumbs"] == list(chunk.breadcrumbs)
    assert isinstance(record["content"], str) and record["content"]
