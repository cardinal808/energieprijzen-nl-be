"""0.22.0: double energy tax on grid power that a home battery stores and exports."""

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from conftest import DATA
from energieprijzen_core.pricing import (
    MarketPrice,
    price_points,
    resolve_rates,
    sell_battery,
    sell_battery_grid,
)
from energieprijzen_core.tariff_table import validation_errors

DAY = date(2027, 3, 1)
EB_2027_INCL = 0.08802 * 1.21


@pytest.fixture(scope="module")
def table():
    return json.loads(DATA.read_text())


def _user(table, supplier):
    try:
        resolve_rates(table, supplier, DAY, {})
        return {}
    except Exception:
        return {"markup_import": 0.02}


def _point(table, supplier, user=None, price=0.05):
    user = {**_user(table, supplier), **(user or {})}
    rates = resolve_rates(table, supplier, DAY, user)
    start = datetime(2027, 3, 1, 11, tzinfo=timezone.utc)
    market = [MarketPrice(start + timedelta(minutes=15 * i), start + timedelta(minutes=15 * (i + 1)), price) for i in range(4)]
    return price_points(market, rates, lambda _: True)[0], rates


def test_schema_valid(table):
    assert validation_errors(table) == []


def test_status_to_relief(table):
    expect = {
        "energyzero": True,  # yes, battery linked
        "solaredge_energie": True,
        "frank_energie": True,  # pending from 1-1-2027 (retroactive)
        "vattenfall": True,
        "hegg_energy": None,  # yes, but only with Hegg steering: depends on the user
        "sunergy": None,
        "nextenergy": None,
        "zonneplan": None,  # planned, own battery only
        "essent": None,
        "budget_thuis": None,
        "tibber": None,  # planned without a date
        "pure_energie": None,
        "delta_energie": False,
        "eneco": None,  # nothing on its own site
    }
    for supplier, relief in expect.items():
        _, rates = _point(table, supplier)
        assert rates.battery_tax_relief is relief, supplier


def test_not_before_2027(table):
    rates = resolve_rates(table, "energyzero", date(2026, 12, 31), _user(table, "energyzero"))
    assert rates.battery_tax_relief is None
    assert rates.battery_tax_relief_status is None


def test_grid_battery_export_gets_the_tax_back(table):
    p, rates = _point(table, "energyzero")
    assert rates.battery_tax_relief_settlement == "monthly"
    assert rates.battery_tax_relief_requires == ("battery_link",)
    assert sell_battery_grid(p, rates) == pytest.approx(sell_battery(p, rates) + EB_2027_INCL)


def test_without_relief_equals_sell_battery(table):
    for supplier in ("delta_energie", "hegg_energy", "eneco"):
        p, rates = _point(table, supplier)
        assert sell_battery_grid(p, rates) == sell_battery(p, rates), supplier


def test_user_override_wins(table):
    p, rates = _point(table, "hegg_energy", {"battery_tax_relief": True})
    assert rates.battery_tax_relief is True
    assert sell_battery_grid(p, rates) == pytest.approx(sell_battery(p, rates) + EB_2027_INCL)
    p, rates = _point(table, "energyzero", {"battery_tax_relief": False})
    assert sell_battery_grid(p, rates) == sell_battery(p, rates)


def test_buy_and_sell_unchanged(table):
    """The correction only touches battery export of grid power."""
    p0, _ = _point(table, "energyzero", {"battery_tax_relief": False})
    p1, _ = _point(table, "energyzero", {"battery_tax_relief": True})
    assert (p0.buy, p0.sell) == (p1.buy, p1.sell)


def test_only_own_sources(table):
    """No comparison sites and every entry has a source of the supplier itself."""
    hosts = {
        "energyzero": "energyzero.nl", "solaredge_energie": "energyzero.nl", "hegg_energy": "hegg.energy",
        "sunergy": "sunergy.nl", "frank_energie": "frankenergie.nl", "frank_energie_kwartier": "frankenergie.nl",
        "nextenergy": "nextenergy.nl", "vattenfall": "vattenfall.nl", "zonneplan": "zonneplan.nl",
        "essent": "essent.nl", "budget_thuis": "budgetthuis.nl", "tibber": "tibber.com",
        "pure_energie": "pure-energie.nl", "delta_energie": "deltaenergie.nl",
    }
    found = {k for k, s in table["suppliers"].items() if s.get("battery_tax_relief")}
    assert found == set(hosts)
    for k, host in hosts.items():
        for entry in table["suppliers"][k]["battery_tax_relief"]:
            assert host in entry["source"], k


def test_stable_channel_drops_it(table):
    from energieprijzen_core.compat import downgrade
    from energieprijzen_core.tariff_table import SCHEMA_PATH

    schema = json.loads(SCHEMA_PATH.read_text())
    out, _ = downgrade(table, schema, "0.21.0")
    assert not any("battery_tax_relief" in s for s in out["suppliers"].values())
    assert out["min_core"] == "0.21.0"
