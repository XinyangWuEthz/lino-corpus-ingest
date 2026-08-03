# lino-corpus-ingest

Standalone tool that extracts HTML sitemaps, PDFs and Shopify collections into
the versioned corpus JSON contract consumed by the Lino documentation-assistant.
It ports the Lino `documentation_assistant/_ingest` pipeline into an
independent, publishable package with a stable, schema-validated JSON output.

## What it does

Given a registry of sources (`sources.toml`), for each source it:

1. **Fetches** the raw content — a Joomla `com_osmap` HTML sitemap plus every
   linked page; a PDF (remote download or local file, validated by the `%PDF-`
   magic bytes); or a Shopify collection's structured JSON.
2. **Extracts** sections — HTML headings/body via the stdlib `html.parser`;
   PDFs one section per page via `docling-parse` (with `page_number` set);
   Shopify products via a block-aware HTML renderer that preserves paragraphs,
   lists, headings and simple tables.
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
lino-corpus-ingest build --config sources.toml --output out
```

```bash
lino-corpus-ingest build --output out --source lino-shop-consumables-
```

```bash
lino-corpus-ingest build --output out --dry-run
```

```bash
lino-corpus-ingest build --output out --offline
```

```bash
lino-corpus-ingest build --output out --prune
```

```bash
lino-corpus-ingest validate --corpus out/lino-shop-consumables.json
```

- `--source` selects sources whose `source_id_prefix` starts with the given
  prefix (repeatable).
- `--dry-run` computes without writing and prints a per-source chunk-count diff
  against existing files. It still fetches: the diff is computed from live
  content.
- `--offline` skips sources needing network (local PDFs still build) and errors
  if a selected source needs it.
- `--prune` deletes output `*.json` not produced this run. Pruning is skipped
  when any source failed, so a transient fetch error cannot delete the previous
  good corpus.

The network client uses a 30s timeout and `User-Agent: lino-corpus-ingest`.
The Shopify adapter overrides redirect following per request so it can validate
every hop against the configured origin before it is contacted.

## Source formats

### `html_sitemap`

Fetches a Joomla `com_osmap` sitemap and every page it links to, scoped to the
sitemap's own host.

### `pdf`

Downloads a remote PDF or reads a local one.

The committed `sources.toml` holds only permissioned and first-party sources.
PDF sources reference copyrighted books and must not be committed. Copy the
example and edit it locally:

```bash
cp sources.local.toml.example sources.local.toml
```

```bash
lino-corpus-ingest build --config sources.local.toml --output out
```

`sources.local.toml` and any `source_files/` directory are gitignored. Local
PDF paths must be relative and must stay inside the registry's own directory —
path traversal is rejected.

### `shopify_collection`

Reads Shopify's structured JSON (`/collections/{handle}.json` and
`/collections/{handle}/products.json`) rather than scraping storefront HTML.

```toml
[[source]]
format = "shopify_collection"
source_id_prefix = "lino-shop-consumables-"
title_prefix = "Lino Biotech Consumables"
source_type = "lino_docs"
product_scope = "product"
authority_tier = 1
source_technology = "lino_focal_molography"
applicable_technologies = ["lino_focal_molography"]
claim_types = ["general"]
transferability = "focal_validated"
base_url = "https://shop.lino-biotech.com"
collection_handle = "consumables"
license = "first-party"
```

It produces exactly one record per unique upstream product, plus one collection
overview record. Variants live **inside** their product record rather than
becoming near-identical documents of their own.

`base_url` must be HTTPS with no path, query, fragment or credentials, and is
validated when the registry loads — before any request is made.
`collection_handle` must be a lowercase Shopify handle (`[a-z0-9-]`); the
pattern is a security control, because the handle is interpolated into a URL
path. Every request, response and redirect hop is re-checked against that
pinned origin, and every emitted URL is built from the configured origin plus a
validated handle, never from a response body.

#### Included and excluded fields

Ingested (stable catalogue facts):

| Field | Source |
|---|---|
| Product title, description | `title`, `body_html` |
| Product type, vendor, tags | `product_type`, `vendor`, `tags` |
| Option names and values | `options[]` |
| Variant title and SKU | `variants[].title`, `variants[].sku` |
| Canonical product URL | `https://{origin}/products/{handle}` |
| Collection title, description | `collection.title`, `collection.description` |

Deliberately excluded, and asserted absent by the test suite:

`price`, `compare_at_price`, `available`/availability, inventory, `grams`,
`requires_shipping`, `taxable`, `created_at`, `updated_at`, `published_at`,
`images`/`featured_image` and any image URL, cart and checkout content, and
Shopify theme/navigation markup.

**No structured price, stock or availability field can reach this corpus** —
those fields have no representation in the normalized model, so the guarantee
is structural rather than a filtering pass that could miss a case.

That is a guarantee about *fields*, not about *prose*. Product descriptions are
free-form merchant text and may still mention a price, a pack size or a lead
time, and `body_html` is ingested as written. Treat the corpus as unable to
answer price and availability questions **authoritatively**: it carries no live
commercial state, and anything of that kind appearing in a description is a
snapshot of whatever the merchant typed, with no guarantee it is current.
Consumers should route such questions to the store rather than to this corpus.

#### Determinism

`meta.source_content_sha256` is computed over the *normalized projection*, not
the raw responses. Shopify stamps `updated_at` on every product and variant and
rotates image CDN query strings, so a raw-bytes fingerprint would change on
essentially every run. Hashing the projection means the value moves if and only
if something the corpus actually contains moved.

Products are ordered by their immutable numeric Shopify id, not by upstream
order: a collection's sort order is merchant-configurable and orders such as
"best-selling" churn on their own. Variants, options, tags and keywords are
likewise sorted by keys that are injective, so a sort can never silently fall
back to network arrival order.

Two responses differing only in price, availability, inventory, timestamps,
image URLs or ordering produce the same hash and byte-identical output.

#### Pagination

Only an **empty** page ends pagination. A short page is not treated as the
last page: it is evidence of the end only if the store actually applied the
requested `limit`, and a store-side default or a query-dropping redirect can
shrink a page. Trusting it would truncate the catalogue with no error, so the
build spends one extra request instead. A page that repeats an earlier page, a
page that adds no new product ids, and exceeding the page cap are all hard
errors — the build fails rather than writing a partial corpus.

Known limitation: `?page=` is offset pagination, so if the upstream catalogue
*shrinks* between two page requests the window shifts and an item can be
missed. The `products_count` cross-check logs a warning when the fetched total
disagrees with the store's own count. It is a warning rather than an error
because the two numbers legitimately differ — `products_count` counts
collection membership while `products.json` returns products published to the
online-store channel.

## Corpus contract

Output shape (see `corpus.schema.json`):

```json
{
  "version": 1,
  "meta": {
    "corpus_format_version": 1,
    "tool_version": "0.2.0",
    "parser_version": "html-blocks==1",
    "source_content_sha256": "<hex>",
    "document_count": 4
  },
  "documents": [ /* record objects */ ]
}
```

`parser_version` identifies whatever actually produced the text:
`docling-parse==<version>` for PDFs, `html-blocks==<version>` for Shopify.

Each document carries: `source_id`, `title`, `path`, `url`, `content`,
`citation`, `breadcrumbs`, `parent_title`, `parent_path`, `domain_tags`,
`keywords`, `aliases`, `answer_types`, `source_type`, `product_scope`,
`authority_tier`. There are no timestamps anywhere, so output is deterministic.

Records additionally carry the Lino taxonomy fields `source_technology`,
`applicable_technologies`, `claim_types` and `transferability` when the registry
entry declares them. A declared value is emitted; an undeclared one is omitted
so Lino's loader applies its own inference from `source_type`/`product_scope`.
All four are optional in the schema, which is why adding them did not move
`CORPUS_FORMAT_VERSION`.

`source_type` accepts `lino_docs`, `code_fact`, `external_reference`,
`scientific_paper`, `vendor_doc` and `glossary` — the set Lino's loader accepts.

`CORPUS_FORMAT_VERSION` (currently `1`) is bumped only on a backward-
incompatible change to this contract; Lino's loader pins it.

## Development

```bash
uv run --extra dev python -m pytest -q
```

```bash
uv run --extra dev ruff check .
```

```bash
uv run --extra dev pyright
```

`corpus.schema.json` and `tests/golden/*.json` are build artifacts of the code,
not hand-maintained copies. After an intentional change, regenerate them:

```bash
uv run --extra dev python tests/_generate_schema.py
```

```bash
cd tests && uv run --extra dev python _generate_goldens.py
```

## License

MIT — see `LICENSE`. This repository contains no copyrighted source material;
the only bundled binary is a synthetic ReportLab-generated test PDF, and the
Shopify fixtures are synthetic rather than lifted from the live store.
