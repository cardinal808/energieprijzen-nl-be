"""Test paths: the core package and the published table live at the repo root."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FIXTURES = Path(__file__).resolve().parent / "fixtures"
DATA = ROOT / "data" / "tariffs.json"
