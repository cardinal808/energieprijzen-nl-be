"""Build the GitHub Pages site: /v2/ with table, schema, meta and test vectors.

Usage: python scripts/build_site.py OUTPUT_DIR

Stops with an error (and builds nothing) if the table fails the schema or
the test vectors do not reproduce.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from energieprijzen_core import __version__  # noqa: E402
from energieprijzen_core.tariff_table import SCHEMA_PATH, load_table  # noqa: E402
from energieprijzen_core.vectors import build_vectors, check_vectors  # noqa: E402

FORMAT_DIR = "v2"

INDEX_HTML = """<!DOCTYPE html>
<html lang="nl">
<head><meta charset="utf-8"><title>Energieprijzen NL/BE</title></head>
<body>
<h1>Energieprijzen NL/BE</h1>
<p>Centrale tarieventabel met de prijsopbouw van Nederlandse en Belgische energieaanbieders.
Zie <a href="https://github.com/cardinal808/energieprijzen-nl-be">de repo</a>.</p>
<ul>
<li><a href="v2/tariffs.json">v2/tariffs.json</a>: de tabel (format 2)</li>
<li><a href="v2/tariffs.schema.json">v2/tariffs.schema.json</a>: het schema</li>
<li><a href="v2/meta.json">v2/meta.json</a>: versie, datum en checksum</li>
<li><a href="v2/testvectors.json">v2/testvectors.json</a>: testvectoren voor afnemers</li>
</ul>
</body>
</html>
"""


def _dump(path: Path, data, compact: bool = False) -> bytes:
    if compact:
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    else:
        text = json.dumps(data, ensure_ascii=False, indent=1)
    raw = (text + "\n").encode("utf-8")
    path.write_bytes(raw)
    return raw


def build(out: Path) -> dict:
    # full JSON Schema is required for publication (needs jsonschema)
    table = load_table(ROOT / "data" / "tariffs.json", schema=True)
    vectors = build_vectors(table)
    errors = check_vectors(vectors, table)
    if errors:
        raise SystemExit("test vectors do not reproduce:\n" + "\n".join(errors[:20]))

    if out.exists():
        shutil.rmtree(out)
    target = out / FORMAT_DIR
    target.mkdir(parents=True)

    raw_table = _dump(target / "tariffs.json", table)
    shutil.copyfile(SCHEMA_PATH, target / "tariffs.schema.json")
    _dump(target / "testvectors.json", vectors, compact=True)
    meta = {
        "format": table["format"],
        "updated": table.get("updated"),
        "core_version": __version__,
        "commit": os.environ.get("GITHUB_SHA"),
        "generated": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "sha256": hashlib.sha256(raw_table).hexdigest(),
    }
    _dump(target / "meta.json", meta)
    (out / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return meta


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    print(json.dumps(build(Path(sys.argv[1])), indent=1))
