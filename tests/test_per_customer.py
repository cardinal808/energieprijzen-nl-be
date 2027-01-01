"""0.25.0: fields whose amount differs per customer (NextEnergy inkoopvergoeding)."""

import json
from datetime import date

import pytest

from conftest import DATA
from energieprijzen_core.pricing import resolve_rates
from energieprijzen_core.tariff_table import validation_errors


@pytest.fixture(scope="module")
def table():
    return json.loads(DATA.read_text())


def test_schema_valid(table):
    assert validation_errors(table) == []


def test_nextenergy_fields_flagged(table):
    r = resolve_rates(table, "nextenergy", date(2027, 3, 1))
    assert r.per_customer == ("markup_import", "markup_export")
    assert r.markup_import == pytest.approx(0.021 / 1.21)  # amount for new customers stays the default


def test_own_value_clears_the_flag(table):
    r = resolve_rates(table, "nextenergy", date(2027, 3, 1), {"markup_import": 0.0219 / 1.21})
    assert r.per_customer == ("markup_export",)
    assert r.markup_import == pytest.approx(0.018099, abs=1e-6)
    r = resolve_rates(table, "nextenergy", date(2027, 3, 1), {"markup_import": 0.018, "markup_export": -0.00827})
    assert r.per_customer == ()


def test_other_suppliers_not_flagged(table):
    for s in ("tibber", "zonneplan", "vandebron"):
        assert resolve_rates(table, s, date(2027, 3, 1), {"markup_import": 0.02, "markup_export": 0.0}).per_customer == ()


def test_stable_channel_drops_it(table):
    from energieprijzen_core.compat import downgrade
    from energieprijzen_core.tariff_table import SCHEMA_PATH

    out, _ = downgrade(table, json.loads(SCHEMA_PATH.read_text()), "0.24.0")
    assert "per_customer" not in json.dumps(out)
