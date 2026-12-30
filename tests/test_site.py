"""The published site and the test vectors."""

import hashlib
import importlib.util
import json

from conftest import DATA, ROOT
from energieprijzen_core.tariff_table import load_table, validation_errors
from energieprijzen_core.vectors import build_vectors, check_vectors


def _build_module():
    spec = importlib.util.spec_from_file_location("build_site", ROOT / "scripts" / "build_site.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_build_site(tmp_path):
    from energieprijzen_core import __version__
    from energieprijzen_core.tariff_table import _version

    meta = _build_module().build(tmp_path / "site")
    v2 = tmp_path / "site" / "v2"
    stable_core = json.loads((ROOT / "data" / "consumers.json").read_text())["zephyr"]["stable_core"]
    files = {p.name for p in v2.iterdir()}
    assert {"tariffs.json", "tariffs.schema.json", "meta.json", "testvectors.json", "next"} <= files
    nxt = v2 / "next"
    assert {"tariffs.json", "tariffs.schema.json", "meta.json", "testvectors.json"} <= {p.name for p in nxt.iterdir()}
    consumer = json.loads((ROOT / "data" / "consumers.json").read_text())["zephyr"]

    # next: for the beta core; the full table once the beta has this core
    full = load_table(DATA)
    nxt_table = json.loads((nxt / "tariffs.json").read_text())
    assert _version(nxt_table["min_core"]) <= _version(consumer["beta_core"])
    assert meta["next"]["core_version"] == consumer["beta_core"]
    if consumer["beta_core"] == __version__:
        assert validation_errors(nxt_table) == []
        assert nxt_table == full
    assert meta["next"]["sha256"] == hashlib.sha256((nxt / "tariffs.json").read_bytes()).hexdigest()

    # stable: never asks more than the stable consumer has
    stable = json.loads((v2 / "tariffs.json").read_text())
    assert _version(stable["min_core"]) <= _version(stable_core)
    assert meta["stable"]["core_version"] == stable_core
    assert meta["stable"]["channel"] == "stable"
    assert meta["stable"]["sha256"] == hashlib.sha256((v2 / "tariffs.json").read_bytes()).hexdigest()
    assert ("downgrade.json" in files) == (stable != full)
    assert json.loads((v2 / "meta.json").read_text())["format"] == 2
    assert (tmp_path / "site" / "index.html").exists()


def test_vectors_cover_core_and_custom():
    table = load_table(DATA)
    doc = build_vectors(table)
    suppliers = {v["supplier"] for v in doc["vectors"]}
    assert {"zonneplan", "anwb_energie", "tibber", "custom"} <= suppliers
    assert check_vectors(doc, table) == []
    # null suppliers carry the user values the consumer must apply
    custom = next(v for v in doc["vectors"] if v["supplier"] == "custom")
    assert custom["user_values"] == {"markup_import": 0.02, "markup_export": -0.0218}
    zonneplan = next(v for v in doc["vectors"] if v["supplier"] == "zonneplan")
    assert zonneplan["user_values"] == {}


def test_vectors_detect_a_wrong_table():
    table = load_table(DATA)
    doc = build_vectors(table)
    changed = json.loads(json.dumps(table))
    period = changed["suppliers"]["zonneplan"]["contracts"]["dynamic"]["periods"][0]
    period["markup_import"]["value"] = 0.03
    assert check_vectors(doc, changed)


def test_vectors_include_dst_free_days_and_2027():
    doc = build_vectors(load_table(DATA))
    days = {v["date"] for v in doc["vectors"]}
    assert {"2026-12-01", "2027-01-05"} <= days <= {"2026-12-01", "2027-01-05", "2027-03-01"}  # 2027-03-01: export rules (0.21.0); all DST-free
    v2027 = next(v for v in doc["vectors"] if v["date"] == "2027-01-05")
    assert all(e["sell_in_saldo"] is None for e in v2027["expected"])
