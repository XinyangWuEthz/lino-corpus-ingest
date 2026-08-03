"""Shopify collection adapter: fetch, validate, and normalize.

Fetches the structured collection JSON (``/collections/{handle}.json`` and
``/collections/{handle}/products.json``) rather than scraping storefront HTML,
then projects each payload onto a closed allowlist of content-bearing fields.

The projection is an allowlist, not a denylist: the normalized dataclasses have
no field for price, compare-at price, availability, inventory, timestamps,
image URLs, or cart/checkout state, so those cannot reach a corpus record even
if Shopify adds more of them. Everything downstream consumes only these types
and never sees raw Shopify JSON, which makes the exclusion structural rather
than a code-review promise.

Transport hardening lives here too: HTTPS-only origin pinning re-asserted on
every request, response and redirect hop; bounded pagination that refuses to
truncate; and bounded retries that honour ``Retry-After``.
"""

import hashlib
import logging
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC
from email.utils import parsedate_to_datetime
from typing import cast

import httpx

from ..html_blocks import render_block_text
from ..registry import ShopifyCollectionSource
from ..shopify_url import (
    Origin,
    ShopifyError,
    ShopifyOriginError,
    parse_origin,
    safe_url,
    validate_handle,
)
from ..text_norm import normalize_inline

logger = logging.getLogger(__name__)

_DEFAULT_PAGE_LIMIT = 250  # Shopify's hard maximum
_DEFAULT_MAX_PAGES = 20
_MAX_REDIRECTS = 3
_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
_JSON_MEDIA_TYPE = "application/json"
_JSON_HEADERS = {"Accept": _JSON_MEDIA_TYPE}
_DELTA_SECONDS = re.compile(r"\d{1,7}")
_COUNT_MISMATCH_FAIL = "fail"


class ShopifyHTTPError(ShopifyError):
    """Raised when the store cannot be reached or returns an unusable status."""


class ShopifyPayloadError(ShopifyError):
    """Raised when a response body is not the expected Shopify JSON shape."""


class ShopifyPaginationError(ShopifyError):
    """Raised when pagination is not advancing or would truncate the catalogue."""


class ShopifyEmptyCollectionError(ShopifyError):
    """Raised when a collection yields no products at all."""


class ShopifyCountMismatchError(ShopifyError):
    """Raised when the fetched product count disagrees with ``products_count``.

    Only raised for sources configured with ``count_mismatch = "fail"``, which
    is the right setting for a first-party store where the two numbers should
    agree and a disagreement means a possibly incomplete snapshot.
    """


@dataclass(frozen=True)
class ShopifyOption:
    name: str
    position: int
    values: tuple[str, ...]


@dataclass(frozen=True)
class ShopifyVariant:
    variant_id: int
    position: int
    title: str
    sku: str
    option_values: tuple[str, ...]


@dataclass(frozen=True)
class ShopifyProduct:
    product_id: int
    handle: str
    title: str
    body_text: str
    vendor: str
    product_type: str
    tags: tuple[str, ...]
    options: tuple[ShopifyOption, ...]
    variants: tuple[ShopifyVariant, ...]


@dataclass(frozen=True)
class ShopifyCollection:
    collection_id: int
    handle: str
    title: str
    description_text: str
    products: tuple[ShopifyProduct, ...]


@dataclass(frozen=True)
class RetryPolicy:
    """Bounded retry with injectable clock and sleep so tests never wait.

    ``Retry-After`` is a floor, never a suggestion: the wait is the larger of
    the server's value and our schedule. Rather than truncate a long
    ``Retry-After`` — which would come back before the store allows and earn a
    harder rate limit — the accumulated wait is bounded by ``total_deadline``
    and the fetch fails outright once honouring the header would exceed it.

    ``sleep``/``now`` must stay builtins or lambdas: a ``def``-defined module
    function installed as a dataclass default would bind ``self``.
    """

    max_attempts: int = 4
    backoff: tuple[float, ...] = (0.5, 1.0, 2.0)
    total_deadline: float = 120.0
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], float] = time.time

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("RetryPolicy.max_attempts must be >= 1")
        if len(self.backoff) < self.max_attempts - 1:
            raise ValueError(
                "RetryPolicy.backoff must cover max_attempts - 1 retries"
            )
        if self.total_deadline < 0:
            raise ValueError("RetryPolicy.total_deadline must be >= 0")


_DEFAULT_RETRY = RetryPolicy()


@dataclass
class _PageCursor:
    ordered: list[Mapping[str, object]] = field(
        default_factory=list[Mapping[str, object]]
    )
    seen_ids: dict[int, int] = field(default_factory=dict[int, int])
    seen_pages: dict[str, int] = field(default_factory=dict[str, int])
    duplicates: int = 0


# -- transport --------------------------------------------------------------


def _send_once(
    client: httpx.Client, request: httpx.Request, origin: Origin
) -> httpx.Response:
    _assert_on_origin(request.url, origin, what="request URL")
    # The injected CLI client sets follow_redirects=True, which would send the
    # request to a redirect target before we could inspect it. The per-request
    # override takes precedence, so every hop is checked before it is made.
    response = client.send(request, follow_redirects=False)
    for hop in response.history:
        _assert_on_origin(hop.url, origin, what="redirect hop")
    _assert_on_origin(response.url, origin, what="response URL")
    return response


def _assert_on_origin(url: httpx.URL, origin: Origin, *, what: str) -> None:
    if url.scheme != "https":
        raise ShopifyOriginError(
            f"{what} left https: {safe_url(url)} uses {url.scheme or '<none>'}://"
        )
    if url.userinfo:
        raise ShopifyOriginError(f"{what} carries userinfo credentials")
    port = url.port or 443
    if url.host != origin.host or port != origin.port:
        raise ShopifyOriginError(
            f"{what} left the configured origin {origin.root}: "
            f"got https://{url.host}:{port}"
        )


def _send_following_redirects(
    client: httpx.Client, request: httpx.Request, origin: Origin
) -> httpx.Response:
    current = request
    for hop in range(_MAX_REDIRECTS + 1):
        response = _send_once(client, current, origin)
        if not response.has_redirect_location:
            return response
        location = response.headers.get("location", "")
        try:
            target = response.url.join(location)
        except httpx.InvalidURL as error:
            raise ShopifyOriginError(
                f"{safe_url(response.url)} redirected to an unparseable Location"
            ) from error
        _assert_on_origin(target, origin, what="redirect target")
        if hop == _MAX_REDIRECTS:
            break
        if not target.query and current.url.query:
            # RFC 3986 resolution drops the query when the Location carries
            # none, which for ordinary CDN canonicalisation would silently
            # discard our limit/page parameters and make the store answer with
            # its default page size.
            target = target.copy_with(query=current.url.query)
        current = client.build_request("GET", target, headers=_JSON_HEADERS)
    raise ShopifyOriginError(
        f"{safe_url(request.url)} exceeded {_MAX_REDIRECTS} redirects"
    )


def _parse_retry_after(value: str | None, retry: RetryPolicy) -> float | None:
    if value is None:
        return None
    text = value.strip()
    if _DELTA_SECONDS.fullmatch(text) is not None:
        return float(text)
    try:
        moment = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        logger.debug("Ignoring unparseable Retry-After header %r", value)
        return None
    if moment.tzinfo is None:
        # A naive date would otherwise be read in the host's local timezone,
        # making retry behaviour machine-dependent.
        moment = moment.replace(tzinfo=UTC)
    return max(moment.timestamp() - retry.now(), 0.0)


def _delay(retry: RetryPolicy, attempt: int, *, retry_after: float | None) -> float:
    scheduled = retry.backoff[attempt - 1]
    if retry_after is None:
        return scheduled
    # Retry-After is a floor. It is never truncated: coming back early is what
    # earns a longer ban. A Retry-After: 0 from a misconfigured proxy still
    # loses to the schedule, so it cannot produce a hot loop.
    return max(retry_after, scheduled)


def _get_json(
    client: httpx.Client,
    url: str,
    origin: Origin,
    retry: RetryPolicy,
    *,
    params: Mapping[str, str] | None = None,
) -> Mapping[str, object]:
    last_error = ""
    spent = 0.0

    def wait(attempt: int, retry_after: float | None) -> None:
        nonlocal spent
        delay = _delay(retry, attempt, retry_after=retry_after)
        if spent + delay > retry.total_deadline:
            raise ShopifyHTTPError(
                f"{url}: retrying would wait {delay:.0f}s "
                f"({spent + delay:.0f}s total), exceeding the "
                f"{retry.total_deadline:.0f}s retry deadline; "
                "failing rather than retrying earlier than the store allows"
            )
        spent += delay
        retry.sleep(delay)

    for attempt in range(1, retry.max_attempts + 1):
        request = client.build_request("GET", url, params=params, headers=_JSON_HEADERS)
        try:
            response = _send_following_redirects(client, request, origin)
        except httpx.TransportError as error:
            last_error = f"transport error: {error}"
            if attempt == retry.max_attempts:
                break
            wait(attempt, None)
            continue

        if response.status_code in _RETRY_STATUSES:
            last_error = f"HTTP {response.status_code}"
            if attempt == retry.max_attempts:
                break
            after = _parse_retry_after(response.headers.get("retry-after"), retry)
            wait(attempt, after)
            continue

        if response.status_code != 200:
            raise ShopifyHTTPError(
                f"{safe_url(response.url)} returned HTTP {response.status_code}"
            )
        return _decode_json_object(response)

    raise ShopifyHTTPError(
        f"{url} failed after {retry.max_attempts} attempt(s): {last_error}"
    )


def _decode_json_object(response: httpx.Response) -> Mapping[str, object]:
    media_type = response.headers.get("content-type", "").split(";", 1)[0].strip()
    if media_type.lower() != _JSON_MEDIA_TYPE:
        # The analogue of the PDF adapter's %PDF- magic-byte check: a password
        # wall or CDN error page served as 200 text/html must fail loudly.
        raise ShopifyPayloadError(
            f"{safe_url(response.url)} returned content-type {media_type!r}, "
            f"expected {_JSON_MEDIA_TYPE}"
        )
    try:
        payload: object = response.json()
    except ValueError as error:
        raise ShopifyPayloadError(
            f"{safe_url(response.url)} did not return valid JSON"
        ) from error
    if not isinstance(payload, dict):
        raise ShopifyPayloadError(
            f"{safe_url(response.url)} returned a JSON "
            f"{type(payload).__name__}, expected an object"
        )
    return cast("Mapping[str, object]", payload)


# -- payload validation -----------------------------------------------------


def _require_int(value: object, what: str) -> int:
    # bool is an int subclass, and True == 1 would collide with product id 1.
    if not isinstance(value, int) or isinstance(value, bool):
        raise ShopifyPayloadError(f"{what} is missing or not an integer")
    return value


def _require_text(value: object, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ShopifyPayloadError(f"{what} is missing or empty")
    return normalize_inline(value)


def _optional_text(value: object, what: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ShopifyPayloadError(f"{what} must be a string")
    return normalize_inline(value)


def _optional_html(value: object, what: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ShopifyPayloadError(f"{what} must be a string")
    return render_block_text(value)


def _require_mappings(value: object, what: str) -> tuple[Mapping[str, object], ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ShopifyPayloadError(f"{what} must be a list")
    items = cast("list[object]", value)
    result: list[Mapping[str, object]] = []
    for item in items:
        if not isinstance(item, dict):
            raise ShopifyPayloadError(f"{what} must contain objects")
        result.append(cast("Mapping[str, object]", item))
    return tuple(result)


def _normalize_tags(value: object, what: str) -> tuple[str, ...]:
    if value is None:
        return ()
    raw: list[str]
    if isinstance(value, str):
        raw = value.split(",")
    elif isinstance(value, list):
        raw = []
        for item in cast("list[object]", value):
            if not isinstance(item, str):
                raise ShopifyPayloadError(f"{what} must contain strings")
            raw.append(item)
    else:
        raise ShopifyPayloadError(f"{what} must be a list or a comma-separated string")
    # Dedupe on the exact normalized string BEFORE sorting: a sort key that is
    # not injective would fall back to input (page-arrival) order.
    distinct = {normalize_inline(tag) for tag in raw}
    distinct.discard("")
    # Case-insensitive for readability, with the exact string as tiebreak so
    # the key stays injective on the deduped set.
    return tuple(sorted(distinct, key=lambda tag: (tag.casefold(), tag)))


def _normalize_option(raw: Mapping[str, object], what: str) -> ShopifyOption:
    values_raw = raw.get("values")
    values: list[str] = []
    if isinstance(values_raw, list):
        for item in cast("list[object]", values_raw):
            if not isinstance(item, str):
                raise ShopifyPayloadError(f"{what} values must be strings")
            text = normalize_inline(item)
            if text not in values:
                values.append(text)
    position = raw.get("position")
    return ShopifyOption(
        name=_optional_text(raw.get("name"), f"{what} name"),
        position=position if isinstance(position, int) and not isinstance(
            position, bool
        ) else 0,
        # Value order is semantic: it is the order variants are built from.
        values=tuple(values),
    )


def _normalize_variant(
    raw: Mapping[str, object], option_count: int, what: str
) -> ShopifyVariant:
    position = raw.get("position")
    options: list[str] = []
    for index in (1, 2, 3):
        options.append(_optional_text(raw.get(f"option{index}"), f"{what} option"))
    if option_count:
        options = options[:option_count]
    else:
        while options and not options[-1]:
            options.pop()
    return ShopifyVariant(
        variant_id=_require_int(raw.get("id"), f"{what} id"),
        position=position if isinstance(position, int) and not isinstance(
            position, bool
        ) else 0,
        title=_optional_text(raw.get("title"), f"{what} title"),
        sku=_optional_text(raw.get("sku"), f"{what} sku"),
        option_values=tuple(options),
    )


def _normalize_product(raw: Mapping[str, object], where: str) -> ShopifyProduct:
    product_id = _require_int(raw.get("id"), f"Shopify product id ({where})")
    what = f"Shopify product {product_id}"
    handle = validate_handle(
        _require_text(raw.get("handle"), f"{what} handle"), context=what
    )
    options = tuple(
        _normalize_option(item, f"{what} option")
        for item in _require_mappings(raw.get("options"), f"{what} options")
    )
    variants = tuple(
        _normalize_variant(item, len(options), f"{what} variant")
        for item in _require_mappings(raw.get("variants"), f"{what} variants")
    )
    return ShopifyProduct(
        product_id=product_id,
        handle=handle,
        title=_require_text(raw.get("title"), f"{what} title"),
        body_text=_optional_html(raw.get("body_html"), f"{what} body_html"),
        vendor=_optional_text(raw.get("vendor"), f"{what} vendor"),
        product_type=_optional_text(raw.get("product_type"), f"{what} product_type"),
        tags=_normalize_tags(raw.get("tags"), f"{what} tags"),
        # Declaration order is NOT cosmetic: options[i] is what variant
        # option{i+1} refers to. Re-sorting them (by a `position` Shopify may
        # omit, leaving every option tied) would desynchronise that mapping and
        # emit factually wrong "Name: value" pairs. It is already deterministic
        # because it is a function of the response array.
        options=options,
        # Variants carry their own option values, so their order is free to be
        # normalized. The variant_id tiebreak keeps the key injective even when
        # `position` is missing and every variant ties at 0.
        variants=tuple(sorted(variants, key=lambda v: (v.position, v.variant_id))),
    )


def _page_fingerprint(products: Sequence[Mapping[str, object]]) -> str:
    joined = ",".join(str(product.get("id")) for product in products)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


# -- fetch ------------------------------------------------------------------


def fetch_shopify_collection(
    entry: ShopifyCollectionSource,
    client: httpx.Client,
    *,
    retry: RetryPolicy | None = None,
    page_limit: int = _DEFAULT_PAGE_LIMIT,
    max_pages: int = _DEFAULT_MAX_PAGES,
) -> ShopifyCollection:
    # Resolved at call time rather than as a default argument so that a test
    # can rebind the module constant and not spend real seconds sleeping.
    retry = retry if retry is not None else _DEFAULT_RETRY
    origin = parse_origin(entry.base_url, context=entry.source_id_prefix)
    handle = validate_handle(entry.collection_handle, context=entry.source_id_prefix)

    payload = _get_json(
        client, f"{origin.root}/collections/{handle}.json", origin, retry
    )
    collection_raw = payload.get("collection")
    if not isinstance(collection_raw, dict):
        raise ShopifyPayloadError(
            f"Shopify collection {handle}: response has no 'collection' object"
        )
    collection = cast("Mapping[str, object]", collection_raw)

    returned = validate_handle(
        _require_text(collection.get("handle"), f"Shopify collection {handle} handle"),
        context=f"collection {handle}",
    )
    if returned != handle:
        # Proves the store served the collection we asked for, not a default
        # one substituted by an internal rewrite.
        raise ShopifyPayloadError(
            f"Shopify collection {handle}: store returned handle {returned!r}"
        )

    products_count = collection.get("products_count")
    if products_count is not None and (
        not isinstance(products_count, int) or isinstance(products_count, bool)
    ):
        raise ShopifyPayloadError(
            f"Shopify collection {handle}: products_count is not an integer"
        )

    raw_products = _fetch_products(
        client, origin, handle, retry, page_limit, max_pages, products_count
    )
    if not raw_products:
        # An empty documents array is structurally schema-valid, so without
        # this a store outage would silently produce an empty corpus.
        raise ShopifyEmptyCollectionError(
            f"Shopify collection {handle} returned no products"
        )

    products = tuple(
        _normalize_product(raw, f"collection {handle}") for raw in raw_products
    )
    if products_count is not None and products_count != len(products):
        # The two numbers can legitimately differ: products_count is served by
        # a different request and counts collection membership, while
        # products.json returns items published to the online-store channel.
        # For a third-party store that is routine, so the default only warns;
        # for a first-party store the numbers should agree and a disagreement
        # means a possibly incomplete snapshot, so the source can opt into
        # failing rather than overwriting a good corpus with a partial one.
        message = (
            f"Shopify collection {handle} reports products_count="
            f"{products_count} but {len(products)} product(s) were fetched"
        )
        if entry.count_mismatch == _COUNT_MISMATCH_FAIL:
            raise ShopifyCountMismatchError(message)
        logger.warning("%s", message)

    return ShopifyCollection(
        collection_id=_require_int(
            collection.get("id"), f"Shopify collection {handle} id"
        ),
        handle=handle,
        title=_require_text(
            collection.get("title"), f"Shopify collection {handle} title"
        ),
        description_text=_optional_html(
            collection.get("description"), f"Shopify collection {handle} description"
        ),
        # Sorting by immutable numeric id rather than upstream order: a
        # collection's sort order is merchant-configurable and "best-selling"
        # churns on its own, which would otherwise reorder documents with no
        # content change.
        products=tuple(sorted(products, key=lambda p: p.product_id)),
    )


def _fetch_products(
    client: httpx.Client,
    origin: Origin,
    handle: str,
    retry: RetryPolicy,
    page_limit: int,
    max_pages: int,
    expected_count: int | None,
) -> tuple[Mapping[str, object], ...]:
    url = f"{origin.root}/collections/{handle}/products.json"
    cursor = _PageCursor()

    # An empty page is the ONLY safe stop signal. A short page is not: it is
    # only evidence of "last page" if the store actually applied our limit, and
    # a redirect or a store-side default can silently shrink it. Stopping there
    # would truncate the catalogue without any error. Costing one extra request
    # per build buys termination that depends on the data, not on the transport.
    for page in range(1, max_pages + 2):
        payload = _get_json(
            client,
            url,
            origin,
            retry,
            params={"limit": str(page_limit), "page": str(page)},
        )
        raw = payload.get("products")
        if not isinstance(raw, list):
            raise ShopifyPayloadError(
                f"Shopify collection {handle}: page {page} has no 'products' array"
            )
        items = cast("list[object]", raw)
        if not items:
            break
        if page > max_pages:
            raise ShopifyPaginationError(
                f"Shopify collection {handle}: pagination exceeded the "
                f"{max_pages}-page cap; aborting rather than truncating"
            )
        products = tuple(
            _require_page_item(item, page, index, handle)
            for index, item in enumerate(items)
        )

        fingerprint = _page_fingerprint(products)
        first_seen = cursor.seen_pages.get(fingerprint)
        if first_seen is not None:
            raise ShopifyPaginationError(
                f"Shopify collection {handle}: page {page} returned the same "
                f"products as page {first_seen}; pagination is not advancing"
            )
        cursor.seen_pages[fingerprint] = page

        added = _absorb_page(cursor, products, page, handle)
        if added == 0:
            raise ShopifyPaginationError(
                f"Shopify collection {handle}: page {page} contained "
                f"{len(products)} product(s) but no new product ids; "
                "pagination is not advancing"
            )
        if expected_count is not None and len(cursor.seen_ids) == expected_count:
            # The store's own count agrees with what we hold, so the catalogue
            # is complete and the probe page would be a wasted request.
            break

    if cursor.duplicates:
        logger.warning(
            "Shopify collection %s: dropped %d duplicate product entr(ies)",
            handle,
            cursor.duplicates,
        )
    return tuple(cursor.ordered)


def _require_page_item(
    item: object, page: int, index: int, handle: str
) -> Mapping[str, object]:
    if not isinstance(item, dict):
        raise ShopifyPayloadError(
            f"Shopify collection {handle}: page {page} item {index} is not an object"
        )
    entry = cast("Mapping[str, object]", item)
    _require_int(
        entry.get("id"),
        f"Shopify collection {handle} page {page} item {index} id",
    )
    return entry


def _absorb_page(
    cursor: _PageCursor,
    products: tuple[Mapping[str, object], ...],
    page: int,
    handle: str,
) -> int:
    added = 0
    for product in products:
        product_id = _require_int(product.get("id"), "Shopify product id")
        prior = cursor.seen_ids.get(product_id)
        if prior is not None:
            # Page-window overlap against a mutating catalogue is routine, so
            # first-wins keeps the build green and the output deterministic.
            cursor.duplicates += 1
            logger.debug(
                "Shopify collection %s: product id %d on page %d already seen "
                "on page %d; keeping the first occurrence",
                handle,
                product_id,
                page,
                prior,
            )
            continue
        cursor.seen_ids[product_id] = page
        cursor.ordered.append(product)
        added += 1
    return added
