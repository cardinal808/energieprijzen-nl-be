"""Check a stable-channel table with an OLDER core (run in a subprocess).

Usage: python scripts/stable_check.py OLD_CORE_ROOT TABLE_JSON VECTORS_OUT

OLD_CORE_ROOT is a checkout of this repo at the stable core's commit. The
table must pass that core's full schema, and that core's test vectors must
reproduce; the vectors are written to VECTORS_OUT for /v2/testvectors.json.
"""

import json
import sys
from pathlib import Path

old_root, table_path, vectors_out = sys.argv[1:4]
sys.path.insert(0, old_root)

from energieprijzen_core import __version__  # noqa: E402
from energieprijzen_core.tariff_table import load_table  # noqa: E402
from energieprijzen_core.vectors import build_vectors, check_vectors  # noqa: E402

assert str(Path(sys.modules["energieprijzen_core"].__file__).resolve()).startswith(str(Path(old_root).resolve()))
table = load_table(Path(table_path), schema=True)
vectors = build_vectors(table)
errors = check_vectors(vectors, table)
if errors:
    raise SystemExit("stable vectors do not reproduce:\n" + "\n".join(errors[:20]))
Path(vectors_out).write_text(json.dumps(vectors, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
print(json.dumps({"core_version": __version__, "vectors": len(vectors["vectors"])}))
