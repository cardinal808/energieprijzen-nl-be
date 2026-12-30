"""Build the GitHub Pages site: two channels with table, schema, meta and test vectors.

- /v2/next/: for the core of the latest consumer beta (``beta_core``). If
  that core is older than this one, the table is downgraded and checked
  with that core, like the stable channel. Newer fields appear there once a
  beta has the core and data/consumers.json says so.
- /v2/: the stable channel, for the core of the latest stable consumer
  release (data/consumers.json). If that core is older, the table is
  downgraded (energieprijzen_core.compat) and checked with that older core
  itself, taken from git (needs the full history: fetch-depth 0).

Usage: python scripts/build_site.py OUTPUT_DIR

Stops with an error (and builds nothing) if a table fails its schema or
the test vectors do not reproduce.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from energieprijzen_core import __version__  # noqa: E402
from energieprijzen_core.compat import downgrade  # noqa: E402
from energieprijzen_core.tariff_table import SCHEMA_PATH, _version, load_table  # noqa: E402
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
<li><a href="v2/tariffs.json">v2/tariffs.json</a>: de tabel (format 2), stabiel kanaal</li>
<li><a href="v2/tariffs.schema.json">v2/tariffs.schema.json</a>: het schema</li>
<li><a href="v2/meta.json">v2/meta.json</a>: versie, datum en checksum</li>
<li><a href="v2/testvectors.json">v2/testvectors.json</a>: testvectoren voor afnemers</li>
<li><a href="v2/next/tariffs.json">v2/next/tariffs.json</a>: volledige tabel voor de nieuwste kern (bèta)</li>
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


def _meta(table: dict, raw: bytes, core: str, channel: str, extra: dict | None = None) -> dict:
    meta = {
        "format": table["format"],
        "updated": table.get("updated"),
        "core_version": core,
        "min_core": table.get("min_core"),
        "channel": channel,
        "commit": os.environ.get("GITHUB_SHA"),
        "generated": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    meta.update(extra or {})
    return meta


def _old_core(commit: str, workdir: Path) -> Path:
    """A checkout of the repo at ``commit`` (an older core)."""
    dest = workdir / ("core-" + commit[:12])
    subprocess.run(["git", "-C", str(ROOT), "worktree", "add", "--detach", str(dest), commit], check=True,
                   capture_output=True)
    return dest


def _channel(table: dict, vectors: dict, target: Path, core: str, commit: str | None, name: str) -> tuple[dict, list[str], bytes]:
    """Write one channel for consumers with core ``core``.

    The current core writes the table as is. An older core gets the table
    downgraded (x-downgrade) and checked with that older core itself, taken
    from git at ``commit``: its schema and its own test vectors.
    """
    target.mkdir(parents=True, exist_ok=True)
    if core == __version__:
        raw = _dump(target / "tariffs.json", table)
        shutil.copyfile(SCHEMA_PATH, target / "tariffs.schema.json")
        _dump(target / "testvectors.json", vectors, compact=True)
        return table, [], raw
    if not commit:
        raise SystemExit(f"{name} channel: core {core} is older than {__version__}; consumers.json needs its commit")
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    out, changes = downgrade(table, schema, core)
    raw = _dump(target / "tariffs.json", out)
    with tempfile.TemporaryDirectory() as tmp:
        old = _old_core(commit, Path(tmp))
        try:
            res = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "stable_check.py"), str(old),
                 str(target / "tariffs.json"), str(target / "testvectors.json")],
                capture_output=True, text=True,
            )
            if res.returncode != 0:
                raise SystemExit(f"{name} channel fails with core {core}:\n" + res.stderr[-3000:])
            got = json.loads(res.stdout.strip().splitlines()[-1])["core_version"]
            if got != core:
                raise SystemExit(f"{name}: commit {commit} has core {got}, consumers.json says {core}")
            shutil.copyfile(old / "energieprijzen_core" / "tariffs.schema.json", target / "tariffs.schema.json")
        finally:
            subprocess.run(["git", "-C", str(ROOT), "worktree", "remove", "--force", str(old)], capture_output=True)
    return out, changes, raw


def build(out: Path) -> dict:
    # full JSON Schema is required for publication (needs jsonschema)
    table = load_table(ROOT / "data" / "tariffs.json", schema=True)
    vectors = build_vectors(table)
    errors = check_vectors(vectors, table)
    if errors:
        raise SystemExit("test vectors do not reproduce:\n" + "\n".join(errors[:20]))
    consumer = json.loads((ROOT / "data" / "consumers.json").read_text(encoding="utf-8"))["zephyr"]
    stable_core = consumer["stable_core"]
    beta_core = consumer.get("beta_core") or stable_core
    for label, core in (("stable_core", stable_core), ("beta_core", beta_core)):
        if _version(core) > _version(__version__):
            raise SystemExit(f"consumers.json {label} {core} is newer than this core {__version__}")
    if _version(stable_core) > _version(beta_core):
        raise SystemExit("consumers.json: stable_core is newer than beta_core")

    if out.exists():
        shutil.rmtree(out)
    target = out / FORMAT_DIR

    # next: for the core of the latest beta (all fields that core knows)
    nxt, next_changes, raw_next = _channel(
        table, vectors, target / "next", beta_core, consumer.get("beta_commit") or consumer.get("core_commit"), "next"
    )
    meta_next = _meta(nxt, raw_next, beta_core, "next",
                      {"beta_release": consumer.get("beta_release"),
                       "downgraded_from": __version__ if next_changes else None,
                       "downgrade_changes": len(next_changes)})
    _dump(target / "next" / "meta.json", meta_next)
    if next_changes:
        _dump(target / "next" / "downgrade.json", {"from": __version__, "to": beta_core, "changes": next_changes})

    # stable: for the core of the latest stable consumer release
    stable, changes, raw = _channel(table, vectors, target, stable_core, consumer.get("core_commit"), "stable")
    meta = _meta(stable, raw, stable_core, "stable",
                 {"downgraded_from": __version__ if changes else None, "downgrade_changes": len(changes),
                  "next": "next/meta.json"})
    _dump(target / "meta.json", meta)
    if changes:
        _dump(target / "downgrade.json", {"from": __version__, "to": stable_core, "changes": changes})
    (out / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return {"stable": meta, "next": meta_next}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    print(json.dumps(build(Path(sys.argv[1])), indent=1))
