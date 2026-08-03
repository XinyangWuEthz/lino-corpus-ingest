"""Regenerate the committed ``corpus.schema.json`` from the module definition.

Run manually after an intentional change to ``corpus_schema.CORPUS_JSON_SCHEMA``:

    uv run python tests/_generate_schema.py

``tests/test_schema.py::test_committed_schema_matches_module`` compares the two,
so the committed file is a build artifact of the module rather than a parallel
hand-maintained copy that can silently drift.
"""

import json
from pathlib import Path

from lino_corpus_ingest import CORPUS_JSON_SCHEMA

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "corpus.schema.json"


def main() -> None:
    payload = json.dumps(CORPUS_JSON_SCHEMA, indent=2, ensure_ascii=False) + "\n"
    SCHEMA_PATH.write_text(payload, encoding="utf-8")
    print("Regenerated", SCHEMA_PATH)


if __name__ == "__main__":
    main()
