"""Shopify origin pinning, handle validation and canonical URL construction.

This is a leaf module so that both the registry (which validates ``base_url``
and ``collection_handle`` at load time, before any socket is opened) and the
fetch adapter (which re-asserts the origin on every request, response and
redirect hop) can depend on it without a cycle.

The security property it provides: **no emitted URL is ever taken from a
response body.** Every URL is ``origin.root`` — derived from validated config —
plus a literal path prefix plus a handle that has passed ``validate_handle``.
Because the handle pattern admits only ``[a-z0-9-]``, a handle cannot introduce
an authority, a scheme, a traversal segment, or a percent-encoded one.
"""

import re
from dataclasses import dataclass

import httpx

_HANDLE_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_MAX_HANDLE_LENGTH = 255
_HTTPS_DEFAULT_PORT = 443


class ShopifyError(ValueError):
    """Base class for every Shopify ingestion failure."""


class ShopifyOriginError(ShopifyError):
    """Raised when a URL is not on the configured HTTPS origin."""


class ShopifyHandleError(ShopifyError):
    """Raised when a collection or product handle is not a safe Shopify handle."""


@dataclass(frozen=True)
class Origin:
    """A pinned HTTPS origin. The scheme is always https and is never stored."""

    host: str
    port: int

    @property
    def root(self) -> str:
        if self.port == _HTTPS_DEFAULT_PORT:
            return f"https://{self.host}"
        return f"https://{self.host}:{self.port}"


def parse_origin(base_url: str, *, context: str) -> Origin:
    text = base_url.strip()
    if not text:
        raise ShopifyOriginError(f"Shopify base_url in {context} is empty")
    try:
        url = httpx.URL(text)
    except httpx.InvalidURL as error:
        raise ShopifyOriginError(
            f"Shopify base_url {text!r} in {context} is not a valid URL"
        ) from error
    if url.scheme != "https":
        raise ShopifyOriginError(
            f"Shopify base_url {text!r} in {context} must use https:// "
            f"(got {url.scheme or '<none>'}://)"
        )
    if url.userinfo:
        # Never echo the URL here — it carries a password.
        raise ShopifyOriginError(
            f"Shopify base_url in {context} must not contain userinfo credentials"
        )
    if not url.host:
        raise ShopifyOriginError(
            f"Shopify base_url {text!r} in {context} has no host"
        )
    if url.raw_path not in (b"", b"/"):
        # Collection paths are built absolute, so a configured path or query
        # would be silently discarded. A loud config error beats a silent
        # wrong URL. `raw_path` covers path and query but NOT the fragment,
        # which is checked separately below.
        raise ShopifyOriginError(
            f"Shopify base_url {text!r} in {context} must not include a path "
            "or query"
        )
    if url.fragment:
        raise ShopifyOriginError(
            f"Shopify base_url {text!r} in {context} must not include a fragment"
        )
    return Origin(host=url.host, port=url.port or _HTTPS_DEFAULT_PORT)


def validate_handle(handle: str, *, context: str) -> str:
    text = handle.strip()
    if not text:
        raise ShopifyHandleError(f"Shopify handle in {context} is empty")
    if len(text) > _MAX_HANDLE_LENGTH:
        raise ShopifyHandleError(
            f"Shopify handle in {context} exceeds {_MAX_HANDLE_LENGTH} characters"
        )
    if _HANDLE_PATTERN.fullmatch(text) is None:
        raise ShopifyHandleError(
            f"Shopify handle {text!r} in {context} is not a valid handle "
            "(lowercase a-z, 0-9 and single hyphens only)"
        )
    return text


def collection_url(origin: Origin, handle: str) -> str:
    return f"{origin.root}/collections/{handle}"


def product_url(origin: Origin, handle: str) -> str:
    return f"{origin.root}/products/{handle}"


def safe_url(url: httpx.URL) -> str:
    """Render ``url`` for logs and errors with any credentials removed."""
    return str(url.copy_with(userinfo=b""))
