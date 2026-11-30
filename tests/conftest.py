"""Make the pure-Python core importable without Home Assistant installed."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "custom_components" / "energieprijzen_nl_be"))

FIXTURES = Path(__file__).resolve().parent / "fixtures"
