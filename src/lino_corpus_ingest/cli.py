"""Command-line interface: ``build`` and ``validate`` subcommands.

``build`` fetches each selected source, chunks it into Lino corpus records,
validates the assembled corpus against the schema, detects duplicate
``source_id`` values across the whole run, rejects empty document sets, and
writes each source's corpus atomically. A single source failure makes the
whole run exit nonzero, but other sources still build and a summary is printed.

``validate`` validates an existing corpus file against the schema.
"""

import argparse
import json
import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import httpx

from . import __version__
from .corpus_schema import CorpusValidationError, validate_corpus
from .html_blocks import BLOCK_RENDERER_VERSION
from .pdf_extract import PARSER_VERSION
from .producer import (
    build_external_records,
    build_pdf_records,
    build_shopify_records,
    fetch_pages,
    fetch_pdf,
    fetch_shopify_collection,
    shopify_source_bytes,
)
from .registry import (
    HtmlSitemapSource,
    PdfSource,
    ShopifyCollectionSource,
    Source,
    load_sources,
)
from .writer import Corpus, build_corpus, source_content_sha256, write_corpus

logger = logging.getLogger(__name__)

_USER_AGENT = "lino-corpus-ingest"


def _make_client() -> httpx.Client:
    return httpx.Client(
        timeout=30.0,
        headers={"User-Agent": _USER_AGENT},
        follow_redirects=True,
    )


def _needs_network(entry: Source) -> bool:
    if isinstance(entry, HtmlSitemapSource | ShopifyCollectionSource):
        return True
    if isinstance(entry, PdfSource):
        return entry.path is None
    return True


def _out_name(entry: Source) -> str:
    return entry.source_id_prefix.rstrip("-") + ".json"


@dataclass(frozen=True)
class _BuildResult:
    entry: Source
    out_name: str
    records: tuple[dict[str, object], ...]
    source_bytes: bytes
    parser_version: str


def _build_source(entry: Source, client: httpx.Client) -> _BuildResult:
    parser_version = PARSER_VERSION
    if isinstance(entry, HtmlSitemapSource):
        pages = fetch_pages(entry, client)
        records = build_external_records(pages, entry)
        source_bytes = b"".join(page.html.encode("utf-8") for page in pages)
    elif isinstance(entry, PdfSource):
        pdf = fetch_pdf(entry, client)
        records = build_pdf_records(pdf, entry)
        source_bytes = pdf.content
    elif isinstance(entry, ShopifyCollectionSource):
        collection = fetch_shopify_collection(entry, client)
        records = build_shopify_records(collection, entry)
        # Hashing the normalized projection, not the raw responses: Shopify
        # stamps updated_at on every product, so raw bytes would churn on
        # every unrelated merchant edit.
        source_bytes = shopify_source_bytes(collection)
        # This corpus never touches docling, so reporting its version would
        # misattribute the output.
        parser_version = f"html-blocks=={BLOCK_RENDERER_VERSION}"
    else:
        raise TypeError(f"Unsupported source registry entry: {type(entry).__name__}")
    return _BuildResult(
        entry=entry,
        out_name=_out_name(entry),
        records=records,
        source_bytes=source_bytes,
        parser_version=parser_version,
    )


def _selected_sources(
    entries: tuple[Source, ...], prefixes: list[str]
) -> tuple[Source, ...]:
    if not prefixes:
        return entries
    return tuple(
        entry
        for entry in entries
        if any(entry.source_id_prefix.startswith(prefix) for prefix in prefixes)
    )


def _existing_chunk_count(path: Path) -> int:
    try:
        data: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    if not isinstance(data, dict):
        return 0
    documents = cast("dict[str, object]", data).get("documents")
    if not isinstance(documents, list):
        return 0
    return len(cast("list[object]", documents))


def _run_build(args: argparse.Namespace) -> int:
    config_path = Path(args.config)
    out_dir = Path(args.output)
    entries = load_sources(config_path)
    selected = _selected_sources(entries, args.source)
    if not selected:
        logger.error("No sources matched the given --source filters")
        return 1

    if args.offline:
        blocked = [e for e in selected if _needs_network(e)]
        if blocked:
            names = ", ".join(e.source_id_prefix for e in blocked)
            logger.error("--offline: these selected sources need network: %s", names)
            return 1

    results: list[_BuildResult] = []
    failures: list[str] = []
    with _make_client() as client:
        for entry in selected:
            try:
                result = _build_source(entry, client)
            except Exception as error:  # report and continue with other sources
                failures.append(entry.source_id_prefix)
                logger.error("Source %s failed: %s", entry.source_id_prefix, error)
                continue
            if not result.records:
                failures.append(entry.source_id_prefix)
                logger.error("Source %s produced no documents", entry.source_id_prefix)
                continue
            results.append(result)

    # Duplicate source_id detection across the whole run.
    seen_ids: dict[str, str] = {}
    duplicates: set[str] = set()
    for result in results:
        for record in result.records:
            source_id = str(record["source_id"])
            if source_id in seen_ids:
                duplicates.add(source_id)
            else:
                seen_ids[source_id] = result.out_name
    if duplicates:
        logger.error(
            "Duplicate source_id across run: %s", ", ".join(sorted(duplicates))
        )
        return 1

    corpora: dict[str, Corpus] = {}
    for result in results:
        corpus = build_corpus(
            list(result.records),
            source_content_sha256=source_content_sha256(result.source_bytes),
            parser_version=result.parser_version,
            tool_version=__version__,
        )
        try:
            validate_corpus(corpus)
        except CorpusValidationError as error:
            failures.append(result.entry.source_id_prefix)
            logger.error(
                "Source %s failed schema validation: %s",
                result.entry.source_id_prefix,
                error,
            )
            continue
        corpora[result.out_name] = corpus

    if args.dry_run:
        _print_dry_run_summary(corpora, out_dir)
    else:
        for out_name, corpus in corpora.items():
            write_corpus(corpus, out_dir / out_name)
            logger.info(
                "Wrote %d records to %s",
                len(corpus["documents"]),
                out_name,
            )
        if args.prune and failures:
            # Pruning after a failure would delete the previous good corpus of
            # the very source that just failed, turning a transient store
            # error into data loss.
            logger.warning(
                "Skipping --prune: %d source(s) failed this run", len(failures)
            )
        elif args.prune:
            _prune(out_dir, set(corpora))

    _print_summary(corpora, failures)
    return 1 if failures else 0


def _print_dry_run_summary(corpora: dict[str, Corpus], out_dir: Path) -> None:
    logger.info("Dry run: no files written")
    produced = set(corpora)
    for out_name, corpus in corpora.items():
        new_count = len(corpus["documents"])
        old_count = _existing_chunk_count(out_dir / out_name)
        delta = new_count - old_count
        state = "unchanged" if delta == 0 else f"changed ({delta:+d})"
        logger.info("  %s: %d chunks (%s)", out_name, new_count, state)
    for path in sorted(out_dir.glob("*.json")):
        if path.name not in produced:
            logger.info("  %s: would remain (not produced this run)", path.name)


def _prune(out_dir: Path, produced: set[str]) -> None:
    for path in sorted(out_dir.glob("*.json")):
        if path.name not in produced:
            path.unlink()
            logger.info("Pruned %s (not produced this run)", path.name)


def _print_summary(corpora: dict[str, Corpus], failures: list[str]) -> None:
    total = sum(len(corpus["documents"]) for corpus in corpora.values())
    logger.info(
        "Summary: %d source(s) built, %d document(s), %d failure(s)",
        len(corpora),
        total,
        len(failures),
    )
    if failures:
        logger.error("Failed sources: %s", ", ".join(failures))


def _run_validate(args: argparse.Namespace) -> int:
    corpus_path = Path(args.corpus)
    try:
        obj = json.loads(corpus_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"ERROR: could not read {corpus_path}: {error}", file=sys.stderr)
        return 1
    try:
        validate_corpus(obj)
    except CorpusValidationError as error:
        print(f"INVALID: {error}", file=sys.stderr)
        return 1
    print("OK")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lino-corpus-ingest")
    subparsers = parser.add_subparsers(dest="command", required=True)

    build = subparsers.add_parser("build", help="Build corpus JSON from sources")
    build.add_argument("--config", default="sources.toml", help="Registry TOML path")
    build.add_argument("--output", required=True, help="Output directory")
    build.add_argument(
        "--source",
        action="append",
        default=[],
        metavar="PREFIX",
        help="Only build sources whose source_id_prefix starts with PREFIX "
        "(repeatable)",
    )
    build.add_argument(
        "--dry-run",
        action="store_true",
        help="Compute but do not write; print a diff summary vs existing files",
    )
    build.add_argument(
        "--offline",
        action="store_true",
        help="Skip sources needing network; error if a selected source needs it",
    )
    build.add_argument(
        "--prune",
        action="store_true",
        help="Delete output *.json not produced this run",
    )
    build.add_argument("-v", "--verbose", action="store_true", help="Verbose logging")
    build.set_defaults(func=_run_build)

    validate = subparsers.add_parser(
        "validate", help="Validate an existing corpus JSON file"
    )
    validate.add_argument("--corpus", required=True, help="Corpus JSON path")
    validate.set_defaults(func=_run_validate)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    # The root logger stays at INFO even under -v: raising it to DEBUG would
    # also switch on httpx/httpcore wire logging, whose records can contain
    # request and response headers, including cookies.
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if getattr(args, "verbose", False):
        logging.getLogger(__package__ or "lino_corpus_ingest").setLevel(logging.DEBUG)
    result = args.func(args)
    return int(result)


if __name__ == "__main__":
    sys.exit(main())
