"""Registry parsing for ``shopify_collection`` and the Lino taxonomy fields.

The taxonomy fields (source_technology, applicable_technologies, claim_types,
transferability) are keyword-only with "not declared" sentinels, so registry
files written before they existed keep loading unchanged.
"""

from pathlib import Path

import pytest

from lino_corpus_ingest import (
    HtmlSitemapSource,
    ShopifyCollectionSource,
    load_sources,
)

_SHOPIFY_LINES = [
    "[[source]]",
    'format = "shopify_collection"',
    'source_id_prefix = "lino-shop-consumables-"',
    'title_prefix = "Lino Biotech Consumables"',
    'source_type = "lino_docs"',
    'product_scope = "product"',
    "authority_tier = 1",
    'source_technology = "lino_focal_molography"',
    'applicable_technologies = ["lino_focal_molography"]',
    'claim_types = ["general"]',
    'transferability = "focal_validated"',
    'base_url = "https://shop.lino-biotech.com"',
    'collection_handle = "consumables"',
    'license = "first-party"',
]


def _write(tmp_path: Path, lines: list[str]) -> Path:
    registry_file = tmp_path / "sources.toml"
    registry_file.write_text("\n".join(lines), encoding="utf-8")
    return registry_file


def _shopify_with(**overrides: str) -> list[str]:
    lines: list[str] = []
    for line in _SHOPIFY_LINES:
        key = line.split(" = ")[0]
        if key in overrides:
            replacement = overrides[key]
            if replacement:
                lines.append(replacement)
            continue
        lines.append(line)
    return lines


def test_load_shopify_collection_source(tmp_path: Path) -> None:
    entries = load_sources(_write(tmp_path, _SHOPIFY_LINES))

    assert entries == (
        ShopifyCollectionSource(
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
        ),
    )


def test_taxonomy_fields_default_to_undeclared_sentinels(tmp_path: Path) -> None:
    lines = [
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
    ]
    (entry,) = load_sources(_write(tmp_path, lines))

    assert isinstance(entry, HtmlSitemapSource)
    assert entry.source_technology == ""
    assert entry.applicable_technologies == ()
    assert entry.claim_types == ()
    assert entry.transferability == ""


def test_existing_formats_can_opt_into_taxonomy(tmp_path: Path) -> None:
    lines = [
        "[[source]]",
        'format = "html_sitemap"',
        'source_id_prefix = "sprpages-"',
        'title_prefix = "SPR Pages"',
        'source_type = "external_reference"',
        'product_scope = "science"',
        "authority_tier = 4",
        'source_technology = "spr"',
        'applicable_technologies = ["spr", "biointeraction_general"]',
        'claim_types = ["binding_kinetics", "mechanism"]',
        'transferability = "analogy_only"',
        'base_url = "https://www.sprpages.nl"',
        'sitemap_url = "https://www.sprpages.nl/sitemap"',
        'license = "permission"',
    ]
    (entry,) = load_sources(_write(tmp_path, lines))

    assert entry.source_technology == "spr"
    assert entry.applicable_technologies == ("spr", "biointeraction_general")
    assert entry.claim_types == ("binding_kinetics", "mechanism")
    assert entry.transferability == "analogy_only"


@pytest.mark.parametrize("source_type", ["lino_docs", "code_fact"])
def test_lino_source_types_are_allowed(tmp_path: Path, source_type: str) -> None:
    lines = _shopify_with(source_type=f'source_type = "{source_type}"')
    (entry,) = load_sources(_write(tmp_path, lines))
    assert entry.source_type == source_type


@pytest.mark.parametrize(
    ("key", "line"),
    [
        ("source_technology", 'source_technology = "not_a_technology"'),
        ("applicable_technologies", 'applicable_technologies = ["nope"]'),
        ("claim_types", 'claim_types = ["not_a_claim"]'),
        ("transferability", 'transferability = "maybe"'),
    ],
)
def test_rejects_unknown_taxonomy_values(
    tmp_path: Path, key: str, line: str
) -> None:
    lines = _shopify_with(**{key: line})
    with pytest.raises(ValueError, match=key):
        load_sources(_write(tmp_path, lines))


def test_rejects_non_list_applicable_technologies(tmp_path: Path) -> None:
    lines = _shopify_with(
        applicable_technologies='applicable_technologies = "lino_focal_molography"'
    )
    with pytest.raises(ValueError, match="applicable_technologies"):
        load_sources(_write(tmp_path, lines))


@pytest.mark.parametrize(
    "base_url",
    [
        "http://shop.lino-biotech.com",
        "//shop.lino-biotech.com",
        "shop.lino-biotech.com",
        "https://user:pw@shop.lino-biotech.com",
        "https://shop.lino-biotech.com/eu",
        "https://shop.lino-biotech.com/collections/",
        "https://shop.lino-biotech.com?a=b",
        "",
    ],
)
def test_rejects_invalid_base_url(tmp_path: Path, base_url: str) -> None:
    lines = _shopify_with(base_url=f'base_url = "{base_url}"')
    with pytest.raises(ValueError, match="base_url"):
        load_sources(_write(tmp_path, lines))


@pytest.mark.parametrize(
    ("base_url", "expected"),
    [
        ("https://shop.lino-biotech.com", "https://shop.lino-biotech.com"),
        ("https://shop.lino-biotech.com/", "https://shop.lino-biotech.com"),
        ("https://SHOP.Lino-Biotech.com", "https://shop.lino-biotech.com"),
        ("https://shop.lino-biotech.com:443", "https://shop.lino-biotech.com"),
        ("https://staging.example.com:8443", "https://staging.example.com:8443"),
    ],
)
def test_normalizes_accepted_base_url(
    tmp_path: Path, base_url: str, expected: str
) -> None:
    lines = _shopify_with(base_url=f'base_url = "{base_url}"')
    (entry,) = load_sources(_write(tmp_path, lines))
    assert isinstance(entry, ShopifyCollectionSource)
    assert entry.base_url == expected


@pytest.mark.parametrize(
    "handle",
    [
        "../../admin",
        "x/../../etc",
        "Consumables",
        "consumables?a=b",
        "consum ables",
        "%2e%2e%2fadmin",
        "//evil.example.com",
        "",
        "-leading",
    ],
)
def test_rejects_invalid_collection_handle(tmp_path: Path, handle: str) -> None:
    lines = _shopify_with(collection_handle=f'collection_handle = "{handle}"')
    with pytest.raises(ValueError, match="handle"):
        load_sources(_write(tmp_path, lines))


def test_requires_collection_handle(tmp_path: Path) -> None:
    lines = _shopify_with(collection_handle="")
    with pytest.raises(ValueError, match="collection_handle"):
        load_sources(_write(tmp_path, lines))


def test_requires_base_url(tmp_path: Path) -> None:
    lines = _shopify_with(base_url="")
    with pytest.raises(ValueError, match="base_url"):
        load_sources(_write(tmp_path, lines))


@pytest.mark.parametrize(
    "base_url",
    [
        "https://shop.lino-biotech.com#frag",
        "https://shop.lino-biotech.com/#frag",
    ],
)
def test_rejects_base_url_fragment(tmp_path: Path, base_url: str) -> None:
    lines = _shopify_with(base_url=f'base_url = "{base_url}"')
    with pytest.raises(ValueError, match="fragment"):
        load_sources(_write(tmp_path, lines))


def test_count_mismatch_defaults_to_warn(tmp_path: Path) -> None:
    (entry,) = load_sources(_write(tmp_path, _SHOPIFY_LINES))
    assert isinstance(entry, ShopifyCollectionSource)
    assert entry.count_mismatch == "warn"


def test_count_mismatch_can_be_set_to_fail(tmp_path: Path) -> None:
    lines = [*_SHOPIFY_LINES, 'count_mismatch = "fail"']
    (entry,) = load_sources(_write(tmp_path, lines))
    assert isinstance(entry, ShopifyCollectionSource)
    assert entry.count_mismatch == "fail"


def test_rejects_unknown_count_mismatch(tmp_path: Path) -> None:
    lines = [*_SHOPIFY_LINES, 'count_mismatch = "explode"']
    with pytest.raises(ValueError, match="count_mismatch"):
        load_sources(_write(tmp_path, lines))
