"""End-to-end CLI behaviour for the shopify_collection format.

Network is faked with ``httpx.MockTransport`` monkeypatched into the CLI's
client factory, so the source builds offline against committed fixtures whose
prices, timestamps and image URLs are present in the INPUT precisely so their
absence from the output is asserted.
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import httpx
import pytest

import lino_corpus_ingest.adapters.shopify as shopify_module
import lino_corpus_ingest.cli as cli_module
from lino_corpus_ingest import validate_corpus
from lino_corpus_ingest.adapters.shopify import RetryPolicy

FIXTURES = Path(__file__).parent / "fixtures" / "shopify"
GOLDEN = Path(__file__).parent / "golden"

_BASE = "https://shop.lino-biotech.com"
_OUT_NAME = "lino-shop-consumables.json"

_CONFIG = "\n".join(
    [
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
        f'base_url = "{_BASE}"',
        'collection_handle = "consumables"',
        'license = "first-party"',
    ]
)

Responder = Callable[[httpx.Request], httpx.Response]


def shopify_responder() -> Responder:
    collection = (FIXTURES / "consumables-collection.json").read_text(encoding="utf-8")
    page1 = (FIXTURES / "consumables-products-page1.json").read_text(encoding="utf-8")
    page2 = (FIXTURES / "consumables-products-page2.json").read_text(encoding="utf-8")
    headers = {"content-type": "application/json"}

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/collections/consumables.json":
            return httpx.Response(200, text=collection, headers=headers)
        page = request.url.params.get("page", "1")
        body = page1 if page == "1" else page2
        return httpx.Response(200, text=body, headers=headers)

    return respond


def _patch_client(
    monkeypatch: pytest.MonkeyPatch, responder: Responder
) -> None:
    def make_client() -> httpx.Client:
        return httpx.Client(
            transport=httpx.MockTransport(responder), follow_redirects=True
        )

    monkeypatch.setattr(cli_module, "_make_client", make_client)


def _write_config(tmp_path: Path, body: str = _CONFIG) -> Path:
    config = tmp_path / "sources.toml"
    config.write_text(body, encoding="utf-8")
    return config


def _build(tmp_path: Path, out_dir: Path, *extra: str) -> int:
    config = _write_config(tmp_path)
    return cli_module.main(
        ["build", "--config", str(config), "--output", str(out_dir), *extra]
    )


def _load_json(path: Path) -> dict[str, Any]:
    payload: object = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return cast("dict[str, Any]", payload)


def _corpus(out_dir: Path) -> dict[str, Any]:
    return _load_json(out_dir / _OUT_NAME)


def _documents(out_dir: Path) -> list[dict[str, Any]]:
    documents = _corpus(out_dir)["documents"]
    assert isinstance(documents, list)
    return cast("list[dict[str, Any]]", documents)


def test_build_produces_one_record_per_product_plus_overview(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, shopify_responder())
    out_dir = tmp_path / "out"

    assert _build(tmp_path, out_dir) == 0

    documents = _documents(out_dir)
    upstream = _load_json(FIXTURES / "consumables-products-page1.json")["products"]
    unique_ids = {product["id"] for product in cast("list[dict[str, Any]]", upstream)}
    assert len(documents) == len(unique_ids) + 1


def test_build_matches_golden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, shopify_responder())
    out_dir = tmp_path / "out"
    _build(tmp_path, out_dir)

    assert (out_dir / _OUT_NAME).read_bytes() == (GOLDEN / _OUT_NAME).read_bytes()


def test_build_is_byte_identical_across_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, shopify_responder())
    first = tmp_path / "a"
    second = tmp_path / "b"

    assert _build(tmp_path, first) == 0
    assert _build(tmp_path, second) == 0
    assert (first / _OUT_NAME).read_bytes() == (second / _OUT_NAME).read_bytes()


def test_output_validates_against_the_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, shopify_responder())
    out_dir = tmp_path / "out"
    _build(tmp_path, out_dir)

    validate_corpus(_corpus(out_dir))


def test_meta_reports_the_block_renderer_not_docling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, shopify_responder())
    out_dir = tmp_path / "out"
    _build(tmp_path, out_dir)

    meta = _corpus(out_dir)["meta"]
    assert isinstance(meta, dict)
    parser_version = str(cast("dict[str, Any]", meta)["parser_version"])
    assert "html-blocks" in parser_version
    assert "docling" not in parser_version


def test_no_price_stock_or_timestamp_reaches_the_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, shopify_responder())
    out_dir = tmp_path / "out"
    _build(tmp_path, out_dir)

    raw = (out_dir / _OUT_NAME).read_text(encoding="utf-8").lower()
    for forbidden in (
        "price",
        "49.00",
        "59.00",
        "compare_at",
        "available",
        "inventory",
        "grams",
        "created_at",
        "updated_at",
        "published_at",
        "2026-08-03",
        "cdn.example-shop.test",
        ".png",
        "cart",
        "checkout",
    ):
        assert forbidden not in raw, f"{forbidden!r} leaked into the corpus"


def test_records_carry_lino_taxonomy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, shopify_responder())
    out_dir = tmp_path / "out"
    _build(tmp_path, out_dir)

    for document in _documents(out_dir):
        assert document["source_type"] == "lino_docs"
        assert document["source_technology"] == "lino_focal_molography"
        assert document["applicable_technologies"] == ["lino_focal_molography"]
        assert document["claim_types"] == ["general"]
        assert document["transferability"] == "focal_validated"


def test_skus_and_options_reach_the_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, shopify_responder())
    out_dir = tmp_path / "out"
    _build(tmp_path, out_dir)

    raw = (out_dir / _OUT_NAME).read_text(encoding="utf-8")
    for sku in ("130-141-201", "130-141-204", "130-141-301", "130-141-277"):
        assert sku in raw
    assert "Crimp Cap" in raw
    assert "BF (for backfilling)" in raw


def test_reordered_and_revalued_upstream_produces_identical_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Volatile churn plus reordering must not change a single output byte."""
    baseline_dir = tmp_path / "baseline"
    _patch_client(monkeypatch, shopify_responder())
    assert _build(tmp_path, baseline_dir) == 0

    collection = _load_json(FIXTURES / "consumables-collection.json")
    page1 = _load_json(FIXTURES / "consumables-products-page1.json")
    collection["collection"]["updated_at"] = "2099-01-01T00:00:00+00:00"
    products: list[dict[str, Any]] = list(
        reversed(cast("list[dict[str, Any]]", page1["products"]))
    )
    for index, product in enumerate(products):
        product["updated_at"] = f"2099-01-0{index + 1}T00:00:00+00:00"
        product["created_at"] = "2099-01-01T00:00:00+00:00"
        product["published_at"] = "2099-01-01T00:00:00+00:00"
        product["images"] = [{"src": "https://cdn.example-shop.test/new.png?v=9"}]
        product["variants"] = list(reversed(product["variants"]))
        for variant in product["variants"]:
            variant["price"] = "1234.00"
            variant["compare_at_price"] = "4321.00"
            variant["available"] = False
            variant["grams"] = 999
            variant["updated_at"] = "2099-01-01T00:00:00+00:00"
    churned: dict[str, Any] = {"products": products}
    empty: dict[str, Any] = {"products": []}
    headers = {"content-type": "application/json"}

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/collections/consumables.json":
            return httpx.Response(200, json=collection, headers=headers)
        page = request.url.params.get("page", "1")
        body = churned if page == "1" else empty
        return httpx.Response(200, json=body, headers=headers)

    churned_dir = tmp_path / "churned"
    _patch_client(monkeypatch, respond)
    assert _build(tmp_path, churned_dir) == 0

    assert (churned_dir / _OUT_NAME).read_bytes() == (
        baseline_dir / _OUT_NAME
    ).read_bytes()


def test_offline_refuses_the_network_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def reject(request: httpx.Request) -> httpx.Response:
        raise AssertionError("network must not be used in --offline")

    _patch_client(monkeypatch, reject)
    out_dir = tmp_path / "out"

    assert _build(tmp_path, out_dir, "--offline") == 1
    assert not out_dir.exists()


def test_dry_run_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, shopify_responder())
    out_dir = tmp_path / "out"

    assert _build(tmp_path, out_dir, "--dry-run") == 0
    assert not (out_dir / _OUT_NAME).exists()


def test_source_filter_selects_the_shopify_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, shopify_responder())
    out_dir = tmp_path / "out"

    assert _build(tmp_path, out_dir, "--source", "lino-shop-") == 0
    assert (out_dir / _OUT_NAME).exists()


# -- failure must never destroy existing output ----------------------------


def _failing_responder(status: int = 500) -> Responder:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"errors": "boom"})

    return respond


@pytest.fixture(autouse=True)
def _no_real_sleeping(  # pyright: ignore[reportUnusedFunction]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Retryable statuses would otherwise cost real seconds per test."""
    monkeypatch.setattr(
        shopify_module, "_DEFAULT_RETRY", RetryPolicy(sleep=lambda _: None)
    )


def test_failed_fetch_leaves_previous_output_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir = tmp_path / "out"
    _patch_client(monkeypatch, shopify_responder())
    assert _build(tmp_path, out_dir) == 0
    good = (out_dir / _OUT_NAME).read_bytes()

    _patch_client(monkeypatch, _failing_responder())
    assert _build(tmp_path, out_dir) == 1

    assert (out_dir / _OUT_NAME).read_bytes() == good
    assert not list(out_dir.glob(".*.tmp"))


def test_failed_fetch_with_prune_does_not_delete_previous_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir = tmp_path / "out"
    _patch_client(monkeypatch, shopify_responder())
    assert _build(tmp_path, out_dir) == 0
    good = (out_dir / _OUT_NAME).read_bytes()

    _patch_client(monkeypatch, _failing_responder(503))
    assert _build(tmp_path, out_dir, "--prune") == 1

    assert (out_dir / _OUT_NAME).exists()
    assert (out_dir / _OUT_NAME).read_bytes() == good


def test_empty_collection_fails_and_preserves_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir = tmp_path / "out"
    _patch_client(monkeypatch, shopify_responder())
    assert _build(tmp_path, out_dir) == 0
    good = (out_dir / _OUT_NAME).read_bytes()

    collection = (FIXTURES / "consumables-collection.json").read_text(encoding="utf-8")
    headers = {"content-type": "application/json"}

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/collections/consumables.json":
            return httpx.Response(200, text=collection, headers=headers)
        return httpx.Response(200, json={"products": []}, headers=headers)

    _patch_client(monkeypatch, respond)
    assert _build(tmp_path, out_dir) == 1
    assert (out_dir / _OUT_NAME).read_bytes() == good
