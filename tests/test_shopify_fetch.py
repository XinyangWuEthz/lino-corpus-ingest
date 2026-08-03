"""Shopify fetch adapter: transport hardening, pagination, retry, validation.

Every test drives ``httpx.MockTransport``; the suite never contacts the live
store. Clients are built with ``follow_redirects=True`` to match the CLI, so
the adapter's per-request override is exercised rather than assumed.
"""

from collections.abc import Callable
from dataclasses import fields, is_dataclass, replace
from typing import Any

import httpx
import pytest

from lino_corpus_ingest import ShopifyCollectionSource
from lino_corpus_ingest.adapters.shopify import (
    RetryPolicy,
    ShopifyCountMismatchError,
    ShopifyEmptyCollectionError,
    ShopifyHTTPError,
    ShopifyPaginationError,
    ShopifyPayloadError,
    fetch_shopify_collection,
)
from lino_corpus_ingest.shopify_url import ShopifyHandleError, ShopifyOriginError

_BASE = "https://shop.example.test"
_HANDLE = "consumables"
_COLLECTION_URL = f"{_BASE}/collections/{_HANDLE}.json"
_PRODUCTS_URL = f"{_BASE}/collections/{_HANDLE}/products.json"

Responder = Callable[[httpx.Request], httpx.Response]


def _entry(base_url: str = _BASE, handle: str = _HANDLE) -> ShopifyCollectionSource:
    return ShopifyCollectionSource(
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
        base_url=base_url,
        collection_handle=handle,
    )


def _client(responder: Responder) -> httpx.Client:
    return httpx.Client(
        transport=httpx.MockTransport(responder), follow_redirects=True
    )


def _collection_payload(**overrides: object) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": 681982787959,
        "title": "Consumables",
        "handle": _HANDLE,
        "description": "<p>Consumables for focal molography.</p>",
        "published_at": "2025-10-31T12:32:56+01:00",
        "updated_at": "2026-07-03T15:15:28+02:00",
        "image": None,
        "products_count": 1,
    }
    payload.update(overrides)
    return {"collection": payload}


def _variant(variant_id: int, position: int, sku: str, **overrides: object) -> Any:
    variant: dict[str, Any] = {
        "id": variant_id,
        "title": "2 mL / Crimp Cap",
        "option1": "2 mL",
        "option2": "Crimp Cap",
        "option3": None,
        "sku": sku,
        "requires_shipping": True,
        "taxable": True,
        "featured_image": None,
        "available": True,
        "price": "49.00",
        "grams": 2,
        "compare_at_price": None,
        "position": position,
        "product_id": 111,
        "created_at": "2026-02-13T14:09:37+01:00",
        "updated_at": "2026-08-03T09:18:05+02:00",
    }
    variant.update(overrides)
    return variant


def _product(product_id: int, handle: str, **overrides: object) -> Any:
    product: dict[str, Any] = {
        "id": product_id,
        "title": "Glass vials",
        "handle": handle,
        "body_html": "<p>Transparent glass vials.</p><ul><li>Borosilicate</li></ul>",
        "published_at": "2026-02-13T14:09:37+01:00",
        "created_at": "2026-02-13T14:09:37+01:00",
        "updated_at": "2026-08-03T09:18:05+02:00",
        "vendor": "lino Biotech AG",
        "product_type": "Consumable",
        "tags": ["vials", "storage"],
        "variants": [_variant(901, 1, "130-141-275")],
        "images": [{"src": "https://cdn.example.test/a.png", "id": 5}],
        "options": [
            {"name": "Volume", "position": 1, "values": ["2 mL", "0.3 mL"]},
            {"name": "Closure", "position": 2, "values": ["Crimp Cap", "Screw Cap"]},
        ],
    }
    product.update(overrides)
    return product


def _single_page_responder(
    products: list[Any] | None = None,
    collection: dict[str, Any] | None = None,
) -> Responder:
    items = [_product(111, "glass-vials")] if products is None else products
    payload = collection if collection is not None else _collection_payload()

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(f"/{_HANDLE}.json"):
            return httpx.Response(200, json=payload)
        page = int(request.url.params.get("page", "1"))
        return httpx.Response(200, json={"products": items if page == 1 else []})

    return respond


def _field_names(obj: object) -> set[str]:
    assert is_dataclass(obj) and not isinstance(obj, type)
    return {field.name for field in fields(obj)}


def _fetch(responder: Responder, **kwargs: Any) -> Any:
    with _client(responder) as client:
        return fetch_shopify_collection(_entry(), client, **kwargs)


# -- happy path ------------------------------------------------------------


def test_fetch_single_page_collection() -> None:
    collection = _fetch(_single_page_responder())

    assert collection.collection_id == 681982787959
    assert collection.handle == _HANDLE
    assert collection.title == "Consumables"
    assert collection.description_text == "Consumables for focal molography."
    assert len(collection.products) == 1
    product = collection.products[0]
    assert product.product_id == 111
    assert product.handle == "glass-vials"
    assert product.title == "Glass vials"
    assert product.body_text == "Transparent glass vials.\n\n- Borosilicate"
    assert product.vendor == "lino Biotech AG"
    assert product.product_type == "Consumable"
    assert product.tags == ("storage", "vials")
    assert product.options[0].name == "Volume"
    assert product.options[0].values == ("2 mL", "0.3 mL")
    assert product.variants[0].sku == "130-141-275"
    assert product.variants[0].option_values == ("2 mL", "Crimp Cap")


def test_request_urls_and_query_are_exact() -> None:
    seen: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return _single_page_responder()(request)

    _fetch(respond)

    # products_count agrees with what page 1 delivered, so no probe page.
    assert seen == [_COLLECTION_URL, f"{_PRODUCTS_URL}?limit=250&page=1"]


def test_volatile_fields_are_absent_from_the_normalized_model() -> None:
    collection = _fetch(_single_page_responder())
    product = collection.products[0]
    forbidden = {
        "price",
        "compare_at_price",
        "available",
        "inventory_quantity",
        "created_at",
        "updated_at",
        "published_at",
        "images",
        "image",
        "featured_image",
        "grams",
        "requires_shipping",
        "taxable",
    }
    assert forbidden.isdisjoint(_field_names(product))
    assert forbidden.isdisjoint(_field_names(product.variants[0]))
    assert forbidden.isdisjoint(_field_names(collection))


# -- pagination ------------------------------------------------------------


def _paged_responder(pages: list[list[Any]]) -> Responder:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(f"/{_HANDLE}.json"):
            return httpx.Response(
                200, json=_collection_payload(products_count=None)
            )
        page = int(request.url.params.get("page", "1"))
        items = pages[page - 1] if page - 1 < len(pages) else []
        return httpx.Response(200, json={"products": items})

    return respond


def test_fetch_multi_page_collection() -> None:
    pages = [
        [_product(111, "a"), _product(222, "b")],
        [_product(333, "c"), _product(444, "d")],
        [_product(555, "e")],
    ]
    collection = _fetch(_paged_responder(pages), page_limit=2)

    assert [p.product_id for p in collection.products] == [111, 222, 333, 444, 555]


def test_pagination_stops_on_empty_page() -> None:
    pages = [[_product(111, "a"), _product(222, "b")], []]
    requested: list[int] = []

    base = _paged_responder(pages)

    def respond(request: httpx.Request) -> httpx.Response:
        if "products.json" in request.url.path:
            requested.append(int(request.url.params.get("page", "1")))
        return base(request)

    collection = _fetch(respond, page_limit=2)

    assert [p.product_id for p in collection.products] == [111, 222]
    assert requested == [1, 2]


def test_pagination_does_not_stop_on_a_short_page() -> None:
    """A short page is not evidence of the last page: only an empty page is.

    A store-side default or a query-dropping redirect can shrink a page, and
    stopping there would truncate the catalogue with no error at all.
    """
    requested: list[int] = []
    base = _paged_responder([[_product(111, "a")]])

    def respond(request: httpx.Request) -> httpx.Response:
        if "products.json" in request.url.path:
            requested.append(int(request.url.params.get("page", "1")))
        return base(request)

    collection = _fetch(respond, page_limit=2)

    assert requested == [1, 2]
    assert [p.product_id for p in collection.products] == [111]


def test_exactly_full_last_page_is_not_a_cap_error() -> None:
    """A catalogue of exactly max_pages * page_limit products is complete."""
    pages = [
        [_product(111, "a"), _product(222, "b")],
        [_product(333, "c"), _product(444, "d")],
    ]
    collection = _fetch(_paged_responder(pages), page_limit=2, max_pages=2)

    assert [p.product_id for p in collection.products] == [111, 222, 333, 444]


def test_query_dropping_same_origin_redirect_keeps_pagination() -> None:
    """A Location without a query must not discard limit/page.

    RFC 3986 resolution drops the query, which would make the store answer
    with its default page size and silently truncate the collection.
    """
    seen: list[str] = []
    pages = [
        [_product(111, "a"), _product(222, "b")],
        [_product(333, "c")],
    ]
    base = _paged_responder(pages)

    def respond(request: httpx.Request) -> httpx.Response:
        if "products.json" in request.url.path:
            seen.append(str(request.url))
            if request.url.params.get("page") == "1" and "redirected" not in seen:
                seen.append("redirected")
                return httpx.Response(
                    302, headers={"location": f"/collections/{_HANDLE}/products.json"}
                )
        return base(request)

    collection = _fetch(respond, page_limit=2)

    assert [p.product_id for p in collection.products] == [111, 222, 333]
    assert all("page=" in url for url in seen if url.startswith("http"))


def test_repeated_page_is_rejected() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(f"/{_HANDLE}.json"):
            return httpx.Response(200, json=_collection_payload())
        # A store stuck on page 1 forever.
        return httpx.Response(
            200, json={"products": [_product(111, "a"), _product(222, "b")]}
        )

    with pytest.raises(ShopifyPaginationError, match="not advancing"):
        _fetch(respond, page_limit=2)


def test_reordered_repeat_page_is_rejected() -> None:
    pages = [
        [_product(111, "a"), _product(222, "b")],
        [_product(222, "b"), _product(111, "a")],
    ]
    with pytest.raises(ShopifyPaginationError, match="not advancing"):
        _fetch(_paged_responder(pages), page_limit=2)


def test_page_cap_aborts_rather_than_truncating() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(f"/{_HANDLE}.json"):
            return httpx.Response(200, json=_collection_payload())
        page = int(request.url.params.get("page", "1"))
        first = _product(1000 + page * 2, "a")
        second = _product(1001 + page * 2, "b")
        return httpx.Response(200, json={"products": [first, second]})

    with pytest.raises(ShopifyPaginationError, match="cap"):
        _fetch(respond, page_limit=2, max_pages=3)


def test_duplicate_product_ids_are_deduplicated() -> None:
    pages = [
        [_product(111, "a"), _product(222, "b")],
        [_product(222, "b"), _product(333, "c")],
    ]
    collection = _fetch(_paged_responder(pages), page_limit=2)

    assert [p.product_id for p in collection.products] == [111, 222, 333]


def test_duplicate_within_a_single_page_is_deduplicated() -> None:
    pages = [[_product(111, "a"), _product(111, "a"), _product(222, "b")]]
    collection = _fetch(_paged_responder(pages), page_limit=10)

    assert [p.product_id for p in collection.products] == [111, 222]


# -- HTTP status handling --------------------------------------------------


def test_404_is_not_retried() -> None:
    attempts: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        attempts.append(str(request.url))
        return httpx.Response(404, json={"errors": "Not Found"})

    delays: list[float] = []
    with pytest.raises(ShopifyHTTPError, match="404"):
        _fetch(respond, retry=RetryPolicy(sleep=delays.append))

    assert len(attempts) == 1
    assert delays == []


def test_429_is_retried_then_succeeds() -> None:
    calls: list[int] = []
    base = _single_page_responder()

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(f"/{_HANDLE}.json"):
            calls.append(1)
            if len(calls) < 3:
                return httpx.Response(429)
        return base(request)

    delays: list[float] = []
    collection = _fetch(respond, retry=RetryPolicy(sleep=delays.append))

    assert collection.handle == _HANDLE
    assert delays == [0.5, 1.0]


def test_5xx_is_retried_and_then_exhausts() -> None:
    attempts: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        attempts.append(str(request.url))
        return httpx.Response(503)

    delays: list[float] = []
    with pytest.raises(ShopifyHTTPError, match="attempt"):
        _fetch(respond, retry=RetryPolicy(sleep=delays.append))

    assert len(attempts) == 4
    assert delays == [0.5, 1.0, 2.0]


def test_transport_error_is_retried() -> None:
    attempts: list[int] = []

    def respond(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        raise httpx.ConnectError("boom", request=request)

    delays: list[float] = []
    with pytest.raises(ShopifyHTTPError):
        _fetch(respond, retry=RetryPolicy(sleep=delays.append))

    assert len(attempts) == 4
    assert delays == [0.5, 1.0, 2.0]


# -- Retry-After -----------------------------------------------------------


def _retry_after_responder(header: str) -> Responder:
    state: list[int] = []
    base = _single_page_responder()

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(f"/{_HANDLE}.json") and not state:
            state.append(1)
            return httpx.Response(429, headers={"Retry-After": header})
        return base(request)

    return respond


def test_retry_after_delta_seconds_is_honoured() -> None:
    delays: list[float] = []
    _fetch(_retry_after_responder("7"), retry=RetryPolicy(sleep=delays.append))
    assert delays == [7.0]


def test_retry_after_shorter_than_backoff_does_not_shorten_it() -> None:
    delays: list[float] = []
    _fetch(_retry_after_responder("0"), retry=RetryPolicy(sleep=delays.append))
    assert delays == [0.5]


def test_retry_after_http_date_is_honoured_in_utc() -> None:
    delays: list[float] = []
    # 2015-10-21T07:28:00Z is epoch 1445412480; freeze "now" 60s earlier. The
    # cap is raised so this exercises the date arithmetic, not the cap.
    policy = RetryPolicy(
        sleep=delays.append, now=lambda: 1445412420.0, total_deadline=120.0
    )
    _fetch(_retry_after_responder("Wed, 21 Oct 2015 07:28:00 GMT"), retry=policy)
    assert delays == [60.0]


def test_retry_after_naive_http_date_is_treated_as_utc() -> None:
    delays: list[float] = []
    policy = RetryPolicy(
        sleep=delays.append, now=lambda: 1445412420.0, total_deadline=120.0
    )
    _fetch(_retry_after_responder("Wed, 21 Oct 2015 07:28:00"), retry=policy)
    assert delays == [60.0]


@pytest.mark.parametrize("header", ["soon", "-5", "1.5", "12,13", "", "99999999999"])
def test_unparseable_retry_after_falls_back_to_backoff(header: str) -> None:
    delays: list[float] = []
    _fetch(_retry_after_responder(header), retry=RetryPolicy(sleep=delays.append))
    assert delays == [0.5]


def test_past_retry_after_date_falls_back_to_backoff() -> None:
    delays: list[float] = []
    policy = RetryPolicy(sleep=delays.append, now=lambda: 2_000_000_000.0)
    _fetch(_retry_after_responder("Wed, 21 Oct 2015 07:28:00 GMT"), retry=policy)
    assert delays == [0.5]


# -- payload validation ----------------------------------------------------


def test_malformed_json_is_rejected() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=b"{not json", headers={"content-type": "application/json"}
        )

    with pytest.raises(ShopifyPayloadError, match="JSON"):
        _fetch(respond)


def test_html_error_page_with_200_is_rejected() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, html="<html><body>Password page</body></html>")

    with pytest.raises(ShopifyPayloadError, match="content-type"):
        _fetch(respond)


def test_json_array_instead_of_object_is_rejected() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[1, 2, 3])

    with pytest.raises(ShopifyPayloadError, match="object"):
        _fetch(respond)


def test_missing_collection_object_is_rejected() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"nope": {}})

    with pytest.raises(ShopifyPayloadError, match="collection"):
        _fetch(respond)


def test_unexpected_collection_handle_is_rejected() -> None:
    responder = _single_page_responder(
        collection=_collection_payload(handle="something-else")
    )
    with pytest.raises(ShopifyPayloadError, match="handle"):
        _fetch(responder)


def test_missing_products_array_is_rejected() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(f"/{_HANDLE}.json"):
            return httpx.Response(200, json=_collection_payload())
        return httpx.Response(200, json={"items": []})

    with pytest.raises(ShopifyPayloadError, match="products"):
        _fetch(respond)


@pytest.mark.parametrize("missing", ["id", "title", "handle"])
def test_product_missing_required_field_is_rejected(missing: str) -> None:
    product = _product(111, "glass-vials")
    del product[missing]
    with pytest.raises(ShopifyPayloadError):
        _fetch(_single_page_responder([product]))


def test_boolean_product_id_is_rejected() -> None:
    with pytest.raises(ShopifyPayloadError, match="id"):
        _fetch(_single_page_responder([_product(111, "a", id=True)]))


def test_product_handle_is_validated() -> None:
    product = _product(111, "a")
    product["handle"] = "../../admin"
    with pytest.raises(ShopifyHandleError):
        _fetch(_single_page_responder([product]))


def test_empty_collection_is_rejected() -> None:
    with pytest.raises(ShopifyEmptyCollectionError, match="no products"):
        _fetch(_single_page_responder([]))


def test_products_count_mismatch_warns_but_succeeds(
    caplog: pytest.LogCaptureFixture,
) -> None:
    responder = _single_page_responder(collection=_collection_payload(products_count=9))
    with caplog.at_level("WARNING"):
        collection = _fetch(responder)

    assert len(collection.products) == 1
    assert "products_count" in caplog.text


# -- origin pinning --------------------------------------------------------


def test_offsite_redirect_is_rejected_before_the_target_is_contacted() -> None:
    seen: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(
            302, headers={"location": "https://evil.example.test/steal"}
        )

    with pytest.raises(ShopifyOriginError, match="origin"):
        _fetch(respond)

    assert all("evil.example.test" not in url for url in seen)


def test_protocol_relative_redirect_is_rejected() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "//evil.example.test/x"})

    with pytest.raises(ShopifyOriginError):
        _fetch(respond)


def test_scheme_downgrade_redirect_is_rejected() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            302, headers={"location": "http://shop.example.test/collections/x.json"}
        )

    with pytest.raises(ShopifyOriginError, match="https"):
        _fetch(respond)


def test_same_origin_redirect_is_followed() -> None:
    base = _single_page_responder()

    def respond(request: httpx.Request) -> httpx.Response:
        collection_path = request.url.path == "/collections/consumables.json"
        if collection_path and not request.url.query:
            return httpx.Response(
                302, headers={"location": f"{_BASE}/collections/consumables.json?v=1"}
            )
        if "products.json" in request.url.path:
            return base(request)
        return httpx.Response(200, json=_collection_payload())

    collection = _fetch(respond)
    assert collection.handle == _HANDLE


def test_redirect_loop_is_bounded() -> None:
    hops: list[int] = []

    def respond(request: httpx.Request) -> httpx.Response:
        hops.append(1)
        return httpx.Response(
            302, headers={"location": f"{_BASE}/collections/loop-{len(hops)}.json"}
        )

    with pytest.raises(ShopifyOriginError, match="redirect"):
        _fetch(respond)

    assert len(hops) <= 5


# -- ordering --------------------------------------------------------------


def test_products_are_sorted_by_numeric_id_regardless_of_upstream_order() -> None:
    forward = [_product(333, "c"), _product(111, "a"), _product(222, "b")]
    reverse = list(reversed(forward))

    ids_a = [p.product_id for p in _fetch(_single_page_responder(forward)).products]
    ids_b = [p.product_id for p in _fetch(_single_page_responder(reverse)).products]

    assert ids_a == [111, 222, 333]
    assert ids_a == ids_b


def test_variants_are_sorted_deterministically() -> None:
    product = _product(
        111,
        "a",
        variants=[
            _variant(903, 3, "sku-3"),
            _variant(901, 1, "sku-1"),
            _variant(902, 2, "sku-2"),
        ],
    )
    collection = _fetch(_single_page_responder([product]))

    assert [v.sku for v in collection.products[0].variants] == [
        "sku-1",
        "sku-2",
        "sku-3",
    ]


def test_option_declaration_order_is_preserved() -> None:
    """options[i] is what variant option{i+1} refers to; reordering breaks it."""
    product = _product(
        111,
        "a",
        options=[
            {"name": "Closure", "position": 2, "values": ["Crimp Cap", "Screw Cap"]},
            {"name": "Volume", "position": 1, "values": ["2 mL", "0.3 mL"]},
        ],
        variants=[_variant(901, 1, "sku-1", option1="Crimp Cap", option2="2 mL")],
    )
    collection = _fetch(_single_page_responder([product]))
    normalized = collection.products[0]

    assert [o.name for o in normalized.options] == ["Closure", "Volume"]
    # Value order is semantic too: it is the order variants are built from.
    assert normalized.options[0].values == ("Crimp Cap", "Screw Cap")
    assert normalized.variants[0].option_values == ("Crimp Cap", "2 mL")


def test_options_without_positions_stay_aligned_with_variant_values() -> None:
    """Shopify may omit `position`; alphabetical fallback would mislabel."""
    product = _product(
        111,
        "a",
        options=[
            {"name": "Size", "values": ["Large"]},
            {"name": "Colour", "values": ["Red"]},
        ],
        variants=[_variant(901, 1, "sku-1", option1="Large", option2="Red")],
    )
    collection = _fetch(_single_page_responder([product]))
    normalized = collection.products[0]

    assert [o.name for o in normalized.options] == ["Size", "Colour"]
    assert normalized.variants[0].option_values == ("Large", "Red")


def test_tags_are_deduplicated_and_sorted() -> None:
    product = _product(111, "a", tags=["zeta", "alpha", "zeta", "Beta"])
    collection = _fetch(_single_page_responder([product]))

    assert collection.products[0].tags == ("alpha", "Beta", "zeta")


def test_missing_optional_fields_default_cleanly() -> None:
    product = _product(
        111,
        "a",
        body_html=None,
        vendor="",
        product_type="",
        tags=[],
        options=[],
        variants=[_variant(901, 1, "", option1=None, option2=None, option3=None)],
    )
    collection = _fetch(_single_page_responder([product]))
    normalized = collection.products[0]

    assert normalized.body_text == ""
    assert normalized.tags == ()
    assert normalized.options == ()
    assert normalized.variants[0].sku == ""
    assert normalized.variants[0].option_values == ()


# -- Retry-After is a floor, bounded by a total deadline -------------------


def test_retry_after_60_is_honoured_in_full_then_succeeds() -> None:
    """collection 200 -> products 429 Retry-After: 60 -> products 200."""
    seen: list[str] = []
    base = _single_page_responder()

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(f"/{_HANDLE}.json"):
            return base(request)
        seen.append("products")
        if len(seen) == 1:
            return httpx.Response(429, headers={"Retry-After": "60"})
        return base(request)

    delays: list[float] = []
    collection = _fetch(respond, retry=RetryPolicy(sleep=delays.append))

    # The server asked for 60s; we must not come back before that.
    assert delays == [60.0]
    assert len(collection.products) == 1


def test_retry_after_beyond_the_deadline_fails_immediately() -> None:
    """Truncating a Retry-After would retry earlier than the store allows."""
    delays: list[float] = []
    policy = RetryPolicy(sleep=delays.append, total_deadline=120.0)

    with pytest.raises(ShopifyHTTPError, match="deadline"):
        _fetch(_retry_after_responder("86400"), retry=policy)

    assert delays == []


def test_retry_after_never_shorter_than_the_backoff_schedule() -> None:
    delays: list[float] = []
    _fetch(_retry_after_responder("0"), retry=RetryPolicy(sleep=delays.append))
    assert delays == [0.5]


def test_repeated_retry_after_stops_at_the_total_deadline() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "60"})

    delays: list[float] = []
    policy = RetryPolicy(sleep=delays.append, total_deadline=120.0)
    with pytest.raises(ShopifyHTTPError, match="deadline"):
        _fetch(respond, retry=policy)

    # Two full 60s waits fit the 120s budget; the third would exceed it.
    assert delays == [60.0, 60.0]


# -- products_count terminates pagination ----------------------------------


def test_exact_products_count_stops_without_another_page() -> None:
    """The live collection has 6 products; page 2 is a wasted request."""
    requested: list[int] = []
    products = [_product(100 + n, f"p{n}") for n in range(6)]

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(f"/{_HANDLE}.json"):
            return httpx.Response(200, json=_collection_payload(products_count=6))
        requested.append(int(request.url.params.get("page", "1")))
        page = int(request.url.params.get("page", "1"))
        return httpx.Response(200, json={"products": products if page == 1 else []})

    collection = _fetch(respond)

    assert requested == [1]
    assert len(collection.products) == 6


def test_missing_products_count_still_probes_for_an_empty_page() -> None:
    requested: list[int] = []
    base = _paged_responder([[_product(111, "a")]])

    def respond(request: httpx.Request) -> httpx.Response:
        if "products.json" in request.url.path:
            requested.append(int(request.url.params.get("page", "1")))
        return base(request)

    _fetch(respond, page_limit=2)

    assert requested == [1, 2]


# -- count mismatch is configurable ----------------------------------------


def test_count_mismatch_warns_by_default(caplog: pytest.LogCaptureFixture) -> None:
    responder = _single_page_responder(collection=_collection_payload(products_count=9))
    with caplog.at_level("WARNING"):
        collection = _fetch(responder)

    assert len(collection.products) == 1
    assert "products_count" in caplog.text


def test_count_mismatch_fails_when_configured() -> None:
    responder = _single_page_responder(collection=_collection_payload(products_count=9))
    entry = replace(_entry(), count_mismatch="fail")

    with _client(responder) as client:
        with pytest.raises(ShopifyCountMismatchError, match="products_count"):
            fetch_shopify_collection(entry, client)
