"""Stable channel: the table served to an older core (since 0.21.0)."""

import json

from conftest import DATA, ROOT
from energieprijzen_core.compat import CannotDowngrade, downgrade, newer_fields
from energieprijzen_core.tariff_table import SCHEMA_PATH, _version

SCHEMA = json.loads(SCHEMA_PATH.read_text())


def _since_fields(node):
    out = []
    if isinstance(node, dict):
        for k, v in (node.get("properties") or {}).items():
            if isinstance(v, dict) and "x-since" in v:
                out.append((k, v))
        for v in node.values():
            out += _since_fields(v)
    elif isinstance(node, list):
        for v in node:
            out += _since_fields(v)
    return out


def _keys(node):
    keys = set()
    if isinstance(node, dict):
        for k, v in node.items():
            keys.add(k)
            keys |= _keys(v)
    elif isinstance(node, list):
        for v in node:
            keys |= _keys(v)
    return keys


def test_fields_newer_than_stable_have_a_policy():
    """Every field the stable consumer does not know must say how to serve it."""
    stable = json.loads((ROOT / "data" / "consumers.json").read_text())["zephyr"]["stable_core"]
    missing = [k for k, (since, how) in newer_fields(SCHEMA, stable).items() if how not in ("drop", "nullify")]
    assert missing == []


def test_downgrade_policies_are_valid():
    for name, node in _since_fields(SCHEMA):
        assert node.get("x-downgrade") in (None, "drop", "nullify"), name


def test_stable_table_uses_only_known_fields():
    table = json.loads(DATA.read_text())
    stable = json.loads((ROOT / "data" / "consumers.json").read_text())["zephyr"]["stable_core"]
    out, _ = downgrade(table, SCHEMA, stable)
    too_new = {k for k, (since, _) in newer_fields(SCHEMA, stable).items()}
    assert not (too_new & _keys(out))
    assert _version(out["min_core"]) <= _version(stable)


def test_downgrade_to_0_20_drops_only_the_0_21_rules():
    table = json.loads(DATA.read_text())
    out, changes = downgrade(table, SCHEMA, "0.20.0")
    assert "export_month_floor" not in out["countries"]["NL"]
    assert all(any(f"dropped (since {v})" in c for v in ("0.21.0", "0.22.0", "0.23.0", "0.24.0", "0.25.0")) for c in changes)
    # indications stay as they are for 0.20
    assert "indicative_values" in _keys(out)


def test_downgrade_below_0_19_nullifies_indications():
    table = json.loads(DATA.read_text())
    out, changes = downgrade(table, SCHEMA, "0.18.0")
    assert not ({"indicative", "indicative_sources", "indicative_agree", "indicative_values"} & _keys(out))
    assert any("value null" in c for c in changes)
    # an own-source value is never touched
    assert out["countries"]["NL"]["energy_tax"] == table["countries"]["NL"]["energy_tax"]


def test_field_without_policy_blocks():
    schema = {"properties": {"new_rule": {"type": "number", "x-since": "9.0.0"}}}
    try:
        downgrade({"min_core": "9.0.0", "new_rule": 1}, schema, "0.20.0")
    except CannotDowngrade:
        pass
    else:
        raise AssertionError("expected CannotDowngrade")


def test_full_table_unchanged():
    table = json.loads(DATA.read_text())
    before = json.dumps(table, sort_keys=True)
    downgrade(table, SCHEMA, "0.18.0")
    assert json.dumps(table, sort_keys=True) == before


def test_channels_never_newer_than_their_release():
    """/v2/ and /v2/next/ are downgraded to the stable and beta core (consumers.json)."""
    table = json.loads(DATA.read_text())
    z = json.loads((ROOT / "data" / "consumers.json").read_text())["zephyr"]
    assert _version(z["stable_core"]) <= _version(z["beta_core"])
    for core in (z["stable_core"], z["beta_core"]):
        out, _ = downgrade(table, SCHEMA, core)
        assert _version(out["min_core"]) <= _version(core)
