"""End-to-end CLI tests.

Network is faked via ``httpx.MockTransport`` monkeypatched into the CLI's
client factory, so the SPR html_sitemap source builds offline against the
committed sample fixtures and is asserted equal to the golden output.
"""

import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

import lino_corpus_ingest.cli as cli_module
from lino_corpus_ingest import validate_corpus

FIXTURES = Path(__file__).parent / "fixtures"
GOLDEN = Path(__file__).parent / "golden"

_SITEMAP_URL = "https://www.sprpages.nl/sitemap"
_BASE_URL = "https://www.sprpages.nl"

_SITEMAP_CONFIG = "\n".join(
    [
        "[[source]]",
        'format = "html_sitemap"',
        'source_id_prefix = "sprpages-"',
        'title_prefix = "SPR Pages"',
        'source_type = "external_reference"',
        'product_scope = "science"',
        "authority_tier = 4",
        f'base_url = "{_BASE_URL}"',
        f'sitemap_url = "{_SITEMAP_URL}"',
        'license = "permission"',
    ]
)


def _sitemap_responder() -> Callable[[httpx.Request], httpx.Response]:
    sitemap_html = (FIXTURES / "sample-sitemap.html").read_text(encoding="utf-8")
    page_html = (FIXTURES / "sample-page.html").read_text(encoding="utf-8")

    def respond(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == _SITEMAP_URL:
            return httpx.Response(200, text=sitemap_html)
        # Every content page returns the same sample page HTML.
        return httpx.Response(200, text=page_html)

    return respond


def _patch_client(
    monkeypatch: pytest.MonkeyPatch,
    responder: Callable[[httpx.Request], httpx.Response],
) -> None:
    def make_client() -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(responder))

    monkeypatch.setattr(cli_module, "_make_client", make_client)


def _write_config(tmp_path: Path, body: str) -> Path:
    config = tmp_path / "sources.toml"
    config.write_text(body, encoding="utf-8")
    return config


def test_build_sitemap_matches_golden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, _sitemap_responder())
    config = _write_config(tmp_path, _SITEMAP_CONFIG)
    out_dir = tmp_path / "out"

    code = cli_module.main(["build", "--config", str(config), "--output", str(out_dir)])

    assert code == 0
    produced = (out_dir / "sprpages.json").read_bytes()
    golden = (GOLDEN / "sprpages.json").read_bytes()
    assert produced == golden


def test_build_is_byte_identical_across_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, _sitemap_responder())
    config = _write_config(tmp_path, _SITEMAP_CONFIG)

    out_a = tmp_path / "a"
    out_b = tmp_path / "b"
    assert (
        cli_module.main(["build", "--config", str(config), "--output", str(out_a)]) == 0
    )
    assert (
        cli_module.main(["build", "--config", str(config), "--output", str(out_b)]) == 0
    )

    assert (out_a / "sprpages.json").read_bytes() == (
        out_b / "sprpages.json"
    ).read_bytes()


def test_build_output_validates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, _sitemap_responder())
    config = _write_config(tmp_path, _SITEMAP_CONFIG)
    out_dir = tmp_path / "out"
    cli_module.main(["build", "--config", str(config), "--output", str(out_dir)])
    corpus = json.loads((out_dir / "sprpages.json").read_text(encoding="utf-8"))
    validate_corpus(corpus)


def test_build_offline_errors_on_network_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def reject(request: httpx.Request) -> httpx.Response:
        raise AssertionError("network should not be used in --offline")

    _patch_client(monkeypatch, reject)
    config = _write_config(tmp_path, _SITEMAP_CONFIG)
    out_dir = tmp_path / "out"

    code = cli_module.main(
        ["build", "--config", str(config), "--output", str(out_dir), "--offline"]
    )
    assert code == 1
    assert not out_dir.exists()


def test_build_offline_allows_local_pdf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("docling_parse")
    source_dir = tmp_path / "source_files"
    source_dir.mkdir()
    (source_dir / "guide.pdf").write_bytes(
        (FIXTURES / "kinetic-guide.pdf").read_bytes()
    )
    config = _write_config(
        tmp_path,
        "\n".join(
            [
                "[[source]]",
                'format = "pdf"',
                'source_id_prefix = "local-guide-"',
                'title_prefix = "Local references"',
                'source_type = "scientific_paper"',
                'product_scope = "science"',
                "authority_tier = 3",
                'document_title = "Kinetic Analysis Guide"',
                'path = "source_files/guide.pdf"',
                'license = "internal use"',
            ]
        ),
    )
    out_dir = tmp_path / "out"

    def reject(request: httpx.Request) -> httpx.Response:
        raise AssertionError("network should not be used for local PDF")

    _patch_client(monkeypatch, reject)
    code = cli_module.main(
        ["build", "--config", str(config), "--output", str(out_dir), "--offline"]
    )
    assert code == 0
    payload = json.loads((out_dir / "local-guide.json").read_text(encoding="utf-8"))
    assert payload["documents"]


def test_source_filter_selects_subset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, _sitemap_responder())
    config = _write_config(tmp_path, _SITEMAP_CONFIG)
    out_dir = tmp_path / "out"

    # No source matches this prefix -> error exit, nothing written.
    code = cli_module.main(
        [
            "build",
            "--config",
            str(config),
            "--output",
            str(out_dir),
            "--source",
            "does-not-exist-",
        ]
    )
    assert code == 1


def test_dry_run_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, _sitemap_responder())
    config = _write_config(tmp_path, _SITEMAP_CONFIG)
    out_dir = tmp_path / "out"

    code = cli_module.main(
        ["build", "--config", str(config), "--output", str(out_dir), "--dry-run"]
    )
    assert code == 0
    assert not (out_dir / "sprpages.json").exists()


def test_prune_removes_unproduced_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, _sitemap_responder())
    config = _write_config(tmp_path, _SITEMAP_CONFIG)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    stale = out_dir / "stale.json"
    stale.write_text("{}", encoding="utf-8")

    code = cli_module.main(
        ["build", "--config", str(config), "--output", str(out_dir), "--prune"]
    )
    assert code == 0
    assert not stale.exists()
    assert (out_dir / "sprpages.json").exists()


def test_no_prune_keeps_unknown_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, _sitemap_responder())
    config = _write_config(tmp_path, _SITEMAP_CONFIG)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    stale = out_dir / "stale.json"
    stale.write_text("{}", encoding="utf-8")

    code = cli_module.main(["build", "--config", str(config), "--output", str(out_dir)])
    assert code == 0
    assert stale.exists()


def test_validate_subcommand_ok(tmp_path: Path) -> None:
    corpus = GOLDEN / "sprpages.json"
    code = cli_module.main(["validate", "--corpus", str(corpus)])
    assert code == 0


def test_validate_subcommand_rejects_invalid(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"version": 2, "meta": {}, "documents": []}), "utf-8")
    code = cli_module.main(["validate", "--corpus", str(bad)])
    assert code == 1


def test_verbose_does_not_enable_httpx_wire_logging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """httpx/httpcore DEBUG records can contain headers, including cookies."""
    import logging

    _patch_client(monkeypatch, _sitemap_responder())
    config = _write_config(tmp_path, _SITEMAP_CONFIG)

    for name in ("httpx", "httpcore", "lino_corpus_ingest"):
        logging.getLogger(name).setLevel(logging.NOTSET)
    logging.getLogger().setLevel(logging.WARNING)

    cli_module.main(
        ["build", "--config", str(config), "--output", str(tmp_path / "out"), "-v"]
    )

    assert logging.getLogger("lino_corpus_ingest").getEffectiveLevel() == logging.DEBUG
    assert logging.getLogger("httpx").getEffectiveLevel() > logging.DEBUG
    assert logging.getLogger("httpcore").getEffectiveLevel() > logging.DEBUG
