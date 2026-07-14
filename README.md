# lino-corpus-ingest

Standalone tool that extracts HTML sitemaps and PDFs into the versioned corpus
JSON contract consumed by the Lino documentation-assistant. It ports the Lino
`documentation_assistant/_ingest` pipeline into an independent, publishable
package with a stable, schema-validated JSON output.

## What it does

Given a registry of sources (`sources.toml`), for each source it:

1. **Fetches** the raw bytes — a Joomla `com_osmap` HTML sitemap plus every
   linked page, or a PDF (remote download or local file, validated by the
   `%PDF-` magic bytes).
2. **Extracts** sections — HTML headings/body via the stdlib `html.parser`;
   PDFs one section per page via `docling-parse` (with `page_number` set).
3. **Chunks** each section into citable records with stable `source_id`s,
   breadcrumbs, `#page=N` / `#anchor` path and URL fragments, and citations.
4. **Filters** repeated site chrome (headers/footers/sidebars) via a
   content-based boilerplate detector.
5. **Assembles** a deterministic, timestamp-free corpus and **writes** it
   atomically after validating it against the JSON Schema.

Two runs on identical input produce byte-identical output.

## Install

```bash
uv sync --extra dev
```

## Usage

```bash
# Build the permissioned SPR Pages corpus into ./out
lino-corpus-ingest build --config sources.toml --output out

# Only build sources whose id prefix matches (repeatable)
lino-corpus-ingest build --output out --source sprpages-

# Compute without writing; show per-source chunk-count diff vs existing files
lino-corpus-ingest build --output out --dry-run

# Skip sources needing network (local PDFs still build); error if a selected
# source needs network
lino-corpus-ingest build --output out --offline

# Delete output *.json not produced this run (only with the explicit flag)
lino-corpus-ingest build --output out --prune

# Validate an existing corpus file against the schema
lino-corpus-ingest validate --corpus out/sprpages.json
```

The network client uses a 30s timeout, `User-Agent: lino-corpus-ingest`, and
follows redirects.

## Adding PDF sources

The committed `sources.toml` contains only the permissioned SPR Pages entry.
PDF sources reference copyrighted books and must not be committed. Copy the
example and edit it locally:

```bash
cp sources.local.toml.example sources.local.toml
lino-corpus-ingest build --config sources.local.toml --output out
```

`sources.local.toml` and any `source_files/` directory are gitignored. Local
PDF paths must be relative and stay inside the registry's own directory —
path traversal is rejected.

## Corpus contract

Output shape (see `corpus.schema.json`):

```json
{
  "version": 1,
  "meta": {
    "corpus_format_version": 1,
    "tool_version": "0.1.0",
    "parser_version": "docling-parse==5.11.0",
    "source_content_sha256": "<hex>",
    "document_count": 42
  },
  "documents": [ /* record objects */ ]
}
```

Each document carries: `source_id`, `title`, `path`, `url`, `content`,
`citation`, `breadcrumbs`, `parent_title`, `parent_path`, `domain_tags`,
`keywords`, `aliases`, `answer_types`, `source_type`, `product_scope`,
`authority_tier`. There are no timestamps anywhere, so output is deterministic.

`CORPUS_FORMAT_VERSION` (currently `1`) is bumped only on a backward-
incompatible change to this contract; Lino's loader pins it.

## Development

```bash
uv run --extra dev python -m pytest -q
uv run --extra dev ruff check .
uv run --extra dev pyright
```

## License

MIT — see `LICENSE`. This repository contains no copyrighted source material;
the only bundled binary is a synthetic ReportLab-generated test PDF.
