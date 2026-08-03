"""Shopify record identity, ordering, content shape, and canonical hashing.

The hash is computed over the NORMALIZED projection, not the raw responses:
Shopify stamps ``updated_at`` on every product and variant, so hashing raw
bytes would move the corpus on every unrelated merchant edit.
"""

import json
from dataclasses import replace
from typing import cast

from lino_corpus_ingest import ShopifyCollectionSource, validate_corpus
from lino_corpus_ingest.adapters.shopify import (
    ShopifyCollection,
    ShopifyOption,
    ShopifyProduct,
    ShopifyVariant,
)
from lino_corpus_ingest.shopify_records import (
    build_shopify_records,
    shopify_source_bytes,
)

_ENTRY = ShopifyCollectionSource(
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

_VIALS = ShopifyProduct(
    product_id=15220392984951,
    handle="glas-vials-for-macs-sampler",
    title="Glass vials for MACS Sampler",
    body_text="Transparent glass vials for sample storage.\n\n- Borosilicate",
    vendor="lino Biotech AG",
    product_type="Consumable",
    tags=("storage", "vials"),
    options=(
        ShopifyOption(name="Volume", position=1, values=("2 mL", "0.3 mL")),
        ShopifyOption(
            name="Closure Type", position=2, values=("Crimp Cap", "Screw Cap")
        ),
    ),
    variants=(
        ShopifyVariant(
            variant_id=901,
            position=1,
            title="2 mL / Crimp Cap",
            sku="130-141-275",
            option_values=("2 mL", "Crimp Cap"),
        ),
        ShopifyVariant(
            variant_id=902,
            position=2,
            title="0.3 mL / Screw Cap",
            sku="130-141-276",
            option_values=("0.3 mL", "Screw Cap"),
        ),
    ),
)

_CAPS = ShopifyProduct(
    product_id=15213492994423,
    handle="screw-cap-vials",
    title="Caps for glass vials",
    body_text="Replacement caps with silicone septum.",
    vendor="lino Biotech AG",
    product_type="",
    tags=(),
    options=(ShopifyOption(name="Closure type", position=1, values=("Crimp",)),),
    variants=(
        ShopifyVariant(
            variant_id=801,
            position=1,
            title="Crimp",
            sku="130-141-100",
            option_values=("Crimp",),
        ),
    ),
)


def _collection(*products: ShopifyProduct) -> ShopifyCollection:
    return ShopifyCollection(
        collection_id=681982787959,
        handle="consumables",
        title="Consumables",
        description_text="Consumables for focal molography experiments.",
        products=products or (_CAPS, _VIALS),
    )


def _records() -> tuple[dict[str, object], ...]:
    return build_shopify_records(_collection(), _ENTRY)


def _by_id(records: tuple[dict[str, object], ...], source_id: str) -> dict[str, object]:
    for record in records:
        if record["source_id"] == source_id:
            return record
    raise AssertionError(f"no record with source_id {source_id}")


def _strings(record: dict[str, object], key: str) -> list[str]:
    value = record[key]
    assert isinstance(value, list)
    return [str(item) for item in cast("list[object]", value)]


# -- identity and counts ---------------------------------------------------


def test_record_count_is_products_plus_one_overview() -> None:
    records = _records()
    assert len(records) == 3


def test_product_source_ids_use_the_numeric_shopify_id() -> None:
    records = _records()
    ids = {str(record["source_id"]) for record in records}
    assert ids == {
        "lino-shop-consumables-collection",
        "lino-shop-consumables-product-15213492994423",
        "lino-shop-consumables-product-15220392984951",
    }


def test_source_id_does_not_depend_on_the_title() -> None:
    renamed = replace(_VIALS, title="Completely New Name")
    original = build_shopify_records(_collection(_VIALS), _ENTRY)
    changed = build_shopify_records(_collection(renamed), _ENTRY)

    assert [r["source_id"] for r in original] == [r["source_id"] for r in changed]


def test_canonical_urls_use_the_configured_origin() -> None:
    records = _records()
    product = _by_id(records, "lino-shop-consumables-product-15220392984951")
    overview = _by_id(records, "lino-shop-consumables-collection")

    assert product["url"] == (
        "https://shop.lino-biotech.com/products/glas-vials-for-macs-sampler"
    )
    assert product["path"] == product["url"]
    assert overview["url"] == (
        "https://shop.lino-biotech.com/collections/consumables"
    )
    assert overview["path"] == overview["url"]


def test_records_are_ordered_by_numeric_product_id_after_the_overview() -> None:
    records = _records()
    assert records[0]["source_id"] == "lino-shop-consumables-collection"
    assert [r["source_id"] for r in records[1:]] == [
        "lino-shop-consumables-product-15213492994423",
        "lino-shop-consumables-product-15220392984951",
    ]


def test_reordered_products_produce_identical_records() -> None:
    forward = build_shopify_records(_collection(_CAPS, _VIALS), _ENTRY)
    reverse = build_shopify_records(_collection(_VIALS, _CAPS), _ENTRY)
    assert forward == reverse


# -- content ---------------------------------------------------------------


def test_product_content_carries_description_options_and_variants() -> None:
    product = _by_id(_records(), "lino-shop-consumables-product-15220392984951")
    content = str(product["content"])

    assert content.startswith("Glass vials for MACS Sampler")
    assert "Transparent glass vials for sample storage." in content
    assert "- Borosilicate" in content
    assert "Product type: Consumable" in content
    assert "Volume: 2 mL, 0.3 mL" in content
    assert "130-141-275" in content
    assert "130-141-276" in content
    assert "Closure Type: Crimp Cap" in content


def test_variants_stay_inside_one_product_record() -> None:
    records = build_shopify_records(_collection(_VIALS), _ENTRY)
    prefix = "lino-shop-consumables-product-"
    product_records = [r for r in records if str(r["source_id"]).startswith(prefix)]
    assert len(product_records) == 1
    assert "130-141-275" in str(product_records[0]["content"])
    assert "130-141-276" in str(product_records[0]["content"])


def test_empty_sections_are_omitted() -> None:
    product = _by_id(_records(), "lino-shop-consumables-product-15213492994423")
    content = str(product["content"])
    assert "Product type:" not in content
    assert "Tags:" not in content


def test_overview_lists_every_product_title() -> None:
    overview = _by_id(_records(), "lino-shop-consumables-collection")
    content = str(overview["content"])
    assert "Consumables for focal molography experiments." in content
    assert "Glass vials for MACS Sampler" in content
    assert "Caps for glass vials" in content


def test_breadcrumbs_and_parents() -> None:
    records = _records()
    product = _by_id(records, "lino-shop-consumables-product-15220392984951")
    assert product["breadcrumbs"] == [
        "Lino Biotech Consumables",
        "Consumables",
        "Glass vials for MACS Sampler",
    ]
    assert product["parent_title"] == "Consumables"
    assert product["parent_path"] == (
        "https://shop.lino-biotech.com/collections/consumables"
    )


def test_keywords_include_skus_options_tags_and_are_sorted() -> None:
    product = _by_id(_records(), "lino-shop-consumables-product-15220392984951")
    keywords = _strings(product, "keywords")
    assert keywords == sorted(keywords, key=lambda k: (k.casefold(), k))
    assert "130-141-275" in keywords
    assert "Crimp Cap" in keywords
    assert "vials" in keywords
    assert "Glass vials for MACS Sampler" in keywords
    assert len(keywords) == len(set(keywords))


def test_taxonomy_fields_are_emitted() -> None:
    for record in _records():
        assert record["source_type"] == "lino_docs"
        assert record["product_scope"] == "product"
        assert record["authority_tier"] == 1
        assert record["source_technology"] == "lino_focal_molography"
        assert record["applicable_technologies"] == ["lino_focal_molography"]
        assert record["claim_types"] == ["general"]
        assert record["transferability"] == "focal_validated"


# -- excluded fields -------------------------------------------------------


def test_no_commercial_or_lifecycle_field_reaches_the_records() -> None:
    payload = json.dumps(_records()).lower()
    for forbidden in (
        "price",
        "compare_at",
        "available",
        "inventory",
        "in stock",
        "created_at",
        "updated_at",
        "published_at",
        "cart",
        "checkout",
        "cdn.shopify",
        ".png",
        ".jpg",
    ):
        assert forbidden not in payload


def test_records_validate_against_the_corpus_schema() -> None:
    corpus = {
        "version": 1,
        "meta": {
            "corpus_format_version": 1,
            "tool_version": "0.2.0",
            "parser_version": "html-blocks-1",
            "source_content_sha256": "0" * 64,
            "document_count": len(_records()),
        },
        "documents": list(_records()),
    }
    validate_corpus(corpus)


# -- canonical hashing -----------------------------------------------------


def test_source_bytes_are_stable_across_calls() -> None:
    assert shopify_source_bytes(_collection()) == shopify_source_bytes(_collection())


def test_source_bytes_ignore_product_and_variant_order() -> None:
    forward = shopify_source_bytes(_collection(_CAPS, _VIALS))
    reverse = shopify_source_bytes(_collection(_VIALS, _CAPS))
    assert forward == reverse


def test_source_bytes_change_when_content_changes() -> None:
    baseline = shopify_source_bytes(_collection())
    for mutated in (
        replace(_VIALS, title="Renamed"),
        replace(_VIALS, body_text="Different description"),
        replace(_VIALS, handle="different-handle"),
    ):
        assert shopify_source_bytes(_collection(_CAPS, mutated)) != baseline


def test_source_bytes_change_when_a_sku_changes() -> None:
    baseline = shopify_source_bytes(_collection())
    variant = replace(_VIALS.variants[0], sku="999-999-999")
    mutated = replace(_VIALS, variants=(variant, _VIALS.variants[1]))
    assert shopify_source_bytes(_collection(_CAPS, mutated)) != baseline


def test_source_bytes_change_when_the_product_set_changes() -> None:
    assert shopify_source_bytes(_collection(_VIALS)) != shopify_source_bytes(
        _collection(_CAPS, _VIALS)
    )


def test_source_bytes_are_valid_utf8_json_without_floats() -> None:
    payload: object = json.loads(shopify_source_bytes(_collection()).decode("utf-8"))

    def walk(node: object) -> None:
        assert not isinstance(node, float)
        if isinstance(node, dict):
            for value in cast("dict[str, object]", node).values():
                walk(value)
        elif isinstance(node, list):
            for value in cast("list[object]", node):
                walk(value)

    walk(payload)


def test_source_bytes_exclude_volatile_values() -> None:
    text = shopify_source_bytes(_collection()).decode("utf-8").lower()
    for forbidden in ("price", "available", "updated_at", "grams", "image"):
        assert forbidden not in text


def test_variant_option_pairs_are_labelled_with_the_right_option_names() -> None:
    """options[i] labels option_values[i]; a reorder would swap the labels."""
    product = replace(
        _VIALS,
        options=(
            ShopifyOption(name="Size", position=0, values=("Large",)),
            ShopifyOption(name="Colour", position=0, values=("Red",)),
        ),
        variants=(
            ShopifyVariant(
                variant_id=901,
                position=1,
                title="Large / Red",
                sku="SKU-1",
                option_values=("Large", "Red"),
            ),
        ),
    )
    content = str(
        _by_id(
            build_shopify_records(_collection(product), _ENTRY),
            "lino-shop-consumables-product-15220392984951",
        )["content"]
    )
    assert "Size: Large; Colour: Red" in content
    assert "Colour: Large" not in content
    assert "Size: Red" not in content


def test_padding_empty_option_values_do_not_leave_dangling_separators() -> None:
    product = replace(
        _VIALS,
        options=(
            ShopifyOption(name="Size", position=1, values=("Large",)),
            ShopifyOption(name="Colour", position=2, values=("Red",)),
        ),
        variants=(
            ShopifyVariant(
                variant_id=901,
                position=1,
                title="",
                sku="SKU-2",
                option_values=("Large", ""),
            ),
        ),
    )
    content = str(
        _by_id(
            build_shopify_records(_collection(product), _ENTRY),
            "lino-shop-consumables-product-15220392984951",
        )["content"]
    )
    assert "- SKU SKU-2: Large" in content
    assert ";  " not in content
    assert "- ; " not in content


def test_keywords_include_product_and_collection_handles() -> None:
    records = _records()
    product = _by_id(records, "lino-shop-consumables-product-15220392984951")
    overview = _by_id(records, "lino-shop-consumables-collection")

    assert "glas-vials-for-macs-sampler" in _strings(product, "keywords")
    overview_keywords = _strings(overview, "keywords")
    assert "consumables" in overview_keywords
    assert "glas-vials-for-macs-sampler" in overview_keywords
