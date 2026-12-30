"""Kern 0.23.0: the legal 50% of the bare supply price for every NL contract (2027-2029).

- Energiewet art. 2.34 (amendement Grinwis): the export compensation is at
  least 50% of the agreed supply price excl. energy tax and VAT, for every
  contract type, until 1-1-2030.
- 50% x (market + supply margin), per quarter (or hour), at a market price of 0 or more.
- Tested on the gross compensation. Export costs (a negative markup) may not
  be netted against it and come off afterwards, so net can stay below it.
"""

import copy
from datetime import date, datetime, timedelta, timezone

import pytest

from conftest import DATA
from energieprijzen_core.contract import SUM_TOLERANCE
from energieprijzen_core.contract import MarketPrice
from energieprijzen_core.fixed import FixedContract, fixed_price_points, fixed_rates
from energieprijzen_core.pricing import price_points, resolve_rates, sell_battery
from energieprijzen_core.tariff_table import load_table

DAY = date(2027, 3, 1)


@pytest.fixture(scope="module")
def table():
    return load_table(DATA)


def q(price, hh=12):
    s = datetime(2027, 3, 1, hh, tzinfo=timezone.utc)
    return MarketPrice(s, s + timedelta(minutes=15), price)


def test_formula_is_half_of_market_plus_margin(table):
    r = resolve_rates(table, "vandebron", DAY, {"markup_import": 0.02, "markup_export": 0.0})
    assert r.export_min_supply_ratio == 0.5
    # 50% x (0.01 + 0.02) = 0.015, not 50% x 0.01 + 0.02 = 0.025
    assert price_points([q(0.01)], r)[0].sell == pytest.approx(0.015, abs=SUM_TOLERANCE)


def test_export_costs_come_off_after_the_floor(table):
    r = resolve_rates(table, "vandebron", DAY, {"markup_import": 0.02, "markup_export": -0.03})
    # gross 0.04 >= 0.03: no lift, net 0.04 - 0.03
    assert price_points([q(0.04)], r)[0].sell == pytest.approx(0.01, abs=SUM_TOLERANCE)
    # gross 0.01 < 0.015: lifted to 0.015, then the 0.03 costs: net -0.015 (allowed)
    assert price_points([q(0.01)], r)[0].sell == pytest.approx(-0.015, abs=SUM_TOLERANCE)


def test_negative_market_no_quarter_floor(table):
    r = resolve_rates(table, "vandebron", DAY, {"markup_import": 0.02, "markup_export": 0.0})
    assert price_points([q(-0.05)], r)[0].sell == pytest.approx(-0.05, abs=SUM_TOLERANCE)


def test_battery_export_also_gross(table):
    r = resolve_rates(table, "budget_thuis", DAY, {"markup_import": 0.02})
    assert r.bonus_battery is False
    (p,) = price_points([q(0.0)], r)[:1]
    assert sell_battery(p, r) == pytest.approx(0.5 * 0.02, abs=SUM_TOLERANCE)
    r2 = resolve_rates(table, "vandebron", DAY, {"markup_import": 0.02, "markup_export": -0.03})
    (p2,) = price_points([q(0.01)], r2)[:1]
    assert sell_battery(p2, r2) == pytest.approx(-0.015, abs=SUM_TOLERANCE)


def test_period_value_wins(table):
    t = copy.deepcopy(table)
    for c in t["suppliers"]["vandebron"]["contracts"].values():
        for p in c["periods"]:
            p["export_min_supply_ratio"] = 0.6
    r = resolve_rates(t, "vandebron", DAY, {"markup_import": 0.02, "markup_export": 0.0})
    assert r.export_min_supply_ratio == 0.6


def test_fixed_contract_feed_in_floor(table):
    c = FixedContract(supply=0.10, feed_in=0.02, feed_in_cost=0.01)
    r = fixed_rates(table, DAY, c)
    assert r.export_min_supply_ratio == 0.5
    (p,) = fixed_price_points([q(0.0)], r)
    # feed-in lifted to 0.05, then the costs 0.01 incl. VAT come off
    assert p.sell == pytest.approx(0.05 - 0.01 * 1.21, abs=SUM_TOLERANCE)
    before = fixed_rates(table, date(2026, 12, 1), c)
    assert before.export_min_supply_ratio is None
