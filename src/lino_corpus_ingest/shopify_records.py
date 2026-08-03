"""Normalized Shopify collection -> Lino corpus records + canonical hash.

One record per product plus one collection-overview record. Variants stay
*inside* their product record: a product and its SKUs answer one question, and
splitting them would produce dozens of near-identical documents that dilute
retrieval.

``chunk_page`` is deliberately not reused. It drops any body under 40
characters, which would silently delete a terse product, and it would split a
long description across several records — both incompatible with the guarantee
that the corpus holds exactly one record per upstream product.

``shopify_source_bytes`` hashes the normalized projection rather than the raw
responses. Shopify stamps ``updated_at`` on every product and variant and
rotates image CDN query strings, so a raw-bytes fingerprint would change on
essentially every run; hashing the projection means the value moves if and only
if something the corpus actually contains moved.
"""

import json
from collections.abc import Iterable

from .adapters.shopify import (
    ShopifyCollection,
    ShopifyOption,
    ShopifyProduct,
    ShopifyVariant,
)
from .chunker import domain_tags, source_host
from .html_blocks import BLOCK_RENDERER_VERSION
from .records import taxonomy_fields
from .registry import ShopifyCollectionSource
from .shopify_url import Origin, collection_url, parse_origin, product_url

# Bumped when the projected field set or the canonical encoding changes;
# hashes from different projection versions are not comparable.
SHOPIFY_PROJECTION_VERSION = 1


def build_shopify_records(
    collection: ShopifyCollection, entry: ShopifyCollectionSource
) -> tuple[dict[str, object], ...]:
    origin = parse_origin(entry.base_url, context=entry.source_id_prefix)
    host = source_host(origin.root)
    # Sorted here as well as in the adapter: record order must be a function of
    # the data alone, never of upstream arrival order, whatever the caller
    # hands us. The id is immutable, unlike the merchant-configurable
    # collection sort order.
    ordered = sorted(collection.products, key=lambda product: product.product_id)
    overview = _collection_record(collection, ordered, entry, origin, host)
    products = [
        _product_record(product, collection, entry, origin, host)
        for product in ordered
    ]
    return (overview, *products)


def _collection_record(
    collection: ShopifyCollection,
    ordered: list[ShopifyProduct],
    entry: ShopifyCollectionSource,
    origin: Origin,
    host: str,
) -> dict[str, object]:
    url = collection_url(origin, collection.handle)
    breadcrumbs = (entry.title_prefix, collection.title)
    lines = [collection.title]
    if collection.description_text:
        lines.append(collection.description_text)
    if ordered:
        titles = "\n".join(f"- {product.title}" for product in ordered)
        lines.append(f"Products in this collection:\n{titles}")
    # The handle is what appears in the URL a reader may have in hand, so it
    # is worth retrieving on.
    keywords = _sorted_unique(
        [
            collection.title,
            collection.handle,
            *(product.title for product in ordered),
            *(product.handle for product in ordered),
        ]
    )
    return _record(
        entry=entry,
        source_id=f"{entry.source_id_prefix}collection",
        title=collection.title,
        url=url,
        content="\n\n".join(lines),
        citation=f"{entry.title_prefix} — {collection.title} ({host})",
        breadcrumbs=breadcrumbs,
        parent_title=entry.title_prefix,
        parent_path=origin.root,
        keywords=keywords,
        aliases=_sorted_unique([collection.title]),
        answer_types=["overview", "reference"],
    )


def _product_record(
    product: ShopifyProduct,
    collection: ShopifyCollection,
    entry: ShopifyCollectionSource,
    origin: Origin,
    host: str,
) -> dict[str, object]:
    url = product_url(origin, product.handle)
    breadcrumbs = (entry.title_prefix, collection.title, product.title)
    return _record(
        entry=entry,
        source_id=f"{entry.source_id_prefix}product-{product.product_id}",
        title=product.title,
        url=url,
        content=_product_content(product),
        citation=(
            f"{entry.title_prefix} — {collection.title} "
            f"› {product.title} ({host})"  # noqa: RUF001
        ),
        breadcrumbs=breadcrumbs,
        parent_title=collection.title,
        parent_path=collection_url(origin, collection.handle),
        keywords=_product_keywords(product),
        aliases=_sorted_unique(
            [product.title, *(v.title for v in product.variants)]
        ),
        answer_types=["reference"],
    )


def _product_content(product: ShopifyProduct) -> str:
    blocks = [product.title]
    if product.body_text:
        blocks.append(product.body_text)
    facts: list[str] = []
    if product.product_type:
        facts.append(f"Product type: {product.product_type}")
    if product.vendor:
        facts.append(f"Vendor: {product.vendor}")
    if product.tags:
        facts.append(f"Tags: {', '.join(product.tags)}")
    if facts:
        blocks.append("\n".join(facts))
    if product.options:
        rendered = "\n".join(
            f"- {option.name}: {', '.join(option.values)}"
            for option in product.options
            if option.values
        )
        if rendered:
            blocks.append(f"Options:\n{rendered}")
    if product.variants:
        rendered = "\n".join(
            _variant_line(variant, product.options) for variant in product.variants
        )
        blocks.append(f"Variants:\n{rendered}")
    return "\n\n".join(blocks)


def _variant_line(
    variant: ShopifyVariant, options: tuple[ShopifyOption, ...]
) -> str:
    # A variant may carry padding empties when the product declares more
    # options than this variant uses; they must not leave dangling separators.
    values = [value for value in variant.option_values if value]
    label = variant.title or "; ".join(values) or "Default"
    head = f"- SKU {variant.sku}: {label}" if variant.sku else f"- {label}"
    if len(options) == 1 and values[:1] == [label]:
        # A single-option variant whose title is just that value: naming the
        # option again would render "BF (BF)". The option name is already in
        # the Options block and in the keywords.
        return head
    pairs = [
        f"{options[index].name}: {value}"
        for index, value in enumerate(variant.option_values)
        if index < len(options) and value
    ]
    if not pairs:
        return head
    return f"{head} ({'; '.join(pairs)})"


def _product_keywords(product: ShopifyProduct) -> list[str]:
    terms: list[str] = [product.title, product.handle]
    if product.product_type:
        terms.append(product.product_type)
    terms.extend(product.tags)
    for option in product.options:
        terms.append(option.name)
        terms.extend(option.values)
    for variant in product.variants:
        if variant.sku:
            terms.append(variant.sku)
    return _sorted_unique(terms)


def _sorted_unique(values: Iterable[str]) -> list[str]:
    distinct = {value.strip() for value in values}
    distinct.discard("")
    # Case-insensitive ordering with the exact string as tiebreak, so the key
    # is injective and the sort can never fall back to insertion order.
    return sorted(distinct, key=lambda value: (value.casefold(), value))


def _record(
    *,
    entry: ShopifyCollectionSource,
    source_id: str,
    title: str,
    url: str,
    content: str,
    citation: str,
    breadcrumbs: tuple[str, ...],
    parent_title: str,
    parent_path: str,
    keywords: list[str],
    aliases: list[str],
    answer_types: list[str],
) -> dict[str, object]:
    record: dict[str, object] = {
        "source_id": source_id,
        "title": title,
        "path": url,
        "url": url,
        "content": content,
        "citation": citation,
        "breadcrumbs": list(breadcrumbs),
        "parent_title": parent_title,
        "parent_path": parent_path,
        "domain_tags": list(domain_tags(breadcrumbs)),
        "keywords": keywords,
        "aliases": aliases,
        "answer_types": answer_types,
        "source_type": entry.source_type,
        "product_scope": entry.product_scope,
        "authority_tier": entry.authority_tier,
    }
    record.update(taxonomy_fields(entry))
    return record


# -- canonical projection ---------------------------------------------------


def _option_dict(option: ShopifyOption) -> dict[str, object]:
    return {"name": option.name, "values": list(option.values)}


def _variant_dict(variant: ShopifyVariant) -> dict[str, object]:
    return {
        "id": variant.variant_id,
        "title": variant.title,
        "sku": variant.sku,
        "option_values": list(variant.option_values),
    }


def _product_dict(product: ShopifyProduct) -> dict[str, object]:
    return {
        "id": product.product_id,
        "handle": product.handle,
        "title": product.title,
        "body_text": product.body_text,
        "vendor": product.vendor,
        "product_type": product.product_type,
        "tags": list(product.tags),
        "options": [_option_dict(option) for option in product.options],
        "variants": [_variant_dict(variant) for variant in product.variants],
    }


def shopify_source_bytes(collection: ShopifyCollection) -> bytes:
    """Canonical bytes of the normalized collection, for source_content_sha256.

    Positions are encoded only through the already-sorted sequence order, so
    renumbering options or variants without reordering them does not move the
    hash, while an actual reorder does.
    """
    payload: dict[str, object] = {
        "schema_version": SHOPIFY_PROJECTION_VERSION,
        "renderer_version": BLOCK_RENDERER_VERSION,
        "collection": {
            "id": collection.collection_id,
            "handle": collection.handle,
            "title": collection.title,
            "description_text": collection.description_text,
            "products": [
                _product_dict(product)
                for product in sorted(
                    collection.products, key=lambda p: p.product_id
                )
            ],
        },
    }
    return json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
