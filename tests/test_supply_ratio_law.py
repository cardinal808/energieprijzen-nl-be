"""Kern 0.23.0: the legal 50% of the bare supply price for every NL contract (2027-2029).

- Energiewet art. 2.34 (amendement Grinwis): the export compensation is at
  least 50% of the agreed supply price excl. energy tax and VAT, for every
  contract type, until 1-1-2030.
- 50% x (market + supply margin), tested per calendar month on the weighted
  means of the exported kWh; per quarter (or hour) only where the supplier
  states that method (Zonneplan, NextEnergy).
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
from energieprijzen_core.pricing import TZ, export_month_correction, price_points, resolve_rates, sell_battery
from energieprijzen_core.tariff_table import load_table

DAY = date(2027, 3, 1)


@pytest.fixture(scope="module")
def table():
    return load_table(DATA)


def q(price, hh=12):
    s = datetime(2027, 3, 1, hh, tzinfo=timezone.utc)
    return MarketPrice(s, s + timedelta(minutes=15), price)


def month(prices, kwh_of=lambda p: 1.0):
    """Quarters of March 2027 (local time), cycling through ``prices``."""
    s = datetime(2027, 3, 1, tzinfo=TZ).astimezone(timezone.utc)
    e = datetime(2027, 4, 1, tzinfo=TZ).astimezone(timezone.utc)
    out, i = [], 0
    while s < e:
        out.append(MarketPrice(s, s + timedelta(minutes=15), prices[i % len(prices)]))
        s += timedelta(minutes=15)
        i += 1
    return out


def test_not_per_quarter_by_default(table):
    r = resolve_rates(table, "vandebron", DAY, {"markup_import": 0.02, "markup_export": 0.0})
    assert r.export_month_supply_ratio == 0.5 and r.export_min_supply_ratio is None
    assert price_points([q(0.01)], r)[0].sell == pytest.approx(0.01, abs=SUM_TOLERANCE)


def test_formula_is_half_of_market_plus_margin_over_the_month(table):
    r = resolve_rates(table, "vandebron", DAY, {"markup_import": 0.02, "markup_export": 0.0})
    pts = price_points(month([0.01]), r)
    n = len(pts)
    # 50% x (0.01 + 0.02) = 0.015 per kWh, the month pays 0.01: 0.005 short (not 0.025 - 0.01)
    assert export_month_correction(pts, [1.0] * n, r) == pytest.approx(0.005 * n, abs=1e-6)


def test_month_mean_is_weighted_by_kwh(table):
    r = resolve_rates(table, "vandebron", DAY, {"markup_import": 0.02, "markup_export": 0.0})
    pts = price_points(month([0.0, 0.08]), r)
    kwh = [3.0 if p.market == 0.0 else 1.0 for p in pts]
    n = len(pts) // 2
    gross = n * 0.08
    need = 0.5 * (n * 3 * 0.02 + n * (0.08 + 0.02))
    assert export_month_correction(pts, kwh, r) == pytest.approx(need - gross, abs=1e-6)
    # with more export at the high price the month already complies
    assert export_month_correction(pts, [1.0] * len(pts), r) == 0.0


def test_export_costs_come_off_after_the_floor(table):
    r = resolve_rates(table, "vandebron", DAY, {"markup_import": 0.02, "markup_export": -0.03})
    pts = price_points(month([0.01]), r)
    n = len(pts)
    corr = export_month_correction(pts, [1.0] * n, r)
    # gross 0.01 lifted to 0.015 over the month; the 0.03 costs stay: net -0.015 per kWh
    assert corr == pytest.approx(0.005 * n, abs=1e-6)
    assert (sum(p.sell for p in pts) + corr) / n == pytest.approx(-0.015, abs=1e-6)


def test_negative_month_both_floors(table):
    """The month is lifted to the higher of 0 and 50% of the supply price."""
    r = resolve_rates(table, "vandebron", DAY, {"markup_import": 0.02, "markup_export": 0.0})
    pts = price_points(month([-0.04]), r)
    n = len(pts)
    # 50% x (-0.04 + 0.02) = -0.01 < 0: the legal 0 wins, lift 0.04
    assert export_month_correction(pts, [1.0] * n, r) == pytest.approx(0.04 * n, abs=1e-6)


def test_battery_export_per_quarter_only_with_own_method(table):
    r = resolve_rates(table, "budget_thuis", DAY, {"markup_import": 0.02})
    assert r.bonus_battery is False and r.export_min_supply_ratio is None
    p = price_points([q(0.0)], r)[0]
    assert sell_battery(p, r) == pytest.approx(0.0, abs=SUM_TOLERANCE)
    t = copy.deepcopy(table)
    for c in t["suppliers"]["vandebron"]["contracts"].values():
        for per in c["periods"]:
            per["export_min_supply_ratio"] = 0.5
    r2 = resolve_rates(t, "vandebron", DAY, {"markup_import": 0.02, "markup_export": -0.03})
    p2 = price_points([q(0.01)], r2)[0]
    # per quarter (own method): gross 0.01 -> 0.015, then the 0.03 costs: -0.015
    assert p2.sell == pytest.approx(-0.015, abs=SUM_TOLERANCE)
    assert sell_battery(p2, r2) == pytest.approx(-0.015, abs=SUM_TOLERANCE)


def test_period_value_wins(table):
    t = copy.deepcopy(table)
    for c in t["suppliers"]["vandebron"]["contracts"].values():
        for p in c["periods"]:
            p["export_min_supply_ratio"] = 0.6
    r = resolve_rates(t, "vandebron", DAY, {"markup_import": 0.02, "markup_export": 0.0})
    assert r.export_min_supply_ratio == 0.6 and r.export_month_supply_ratio is None


def test_fixed_contract_feed_in_floor(table):
    c = FixedContract(supply=0.10, feed_in=0.02, feed_in_cost=0.01)
    r = fixed_rates(table, DAY, c)
    assert r.export_min_supply_ratio == 0.5
    (p,) = fixed_price_points([q(0.0)], r)
    # feed-in lifted to 0.05, then the costs 0.01 incl. VAT come off
    assert p.sell == pytest.approx(0.05 - 0.01 * 1.21, abs=SUM_TOLERANCE)
    before = fixed_rates(table, date(2026, 12, 1), c)
    assert before.export_min_supply_ratio is None


def test_own_method_floor_also_at_negative_prices(table):
    """0.24.0: the floor 50% x (market + margin) holds at a negative market price too.

    NextEnergy: "elk uur minstens 50% van de kale leveringsprijs"; the floor
    can itself be negative, so a single hour can still be negative.
    """
    r = resolve_rates(table, "nextenergy", DAY, {"markup_export": 0.0})
    assert r.export_min_supply_ratio == 0.5 and not r.export_min_supply_skip_negative
    mi = r.markup_import
    for market in (-0.005, -0.03):
        p = price_points([q(market)], r)[0]
        expect = max(market, 0.5 * (market + mi))
        assert p.sell - p.sell_parts.bonus == pytest.approx(expect, abs=SUM_TOLERANCE)
    # deep negative: the floor is negative too, so the hour stays negative
    p = price_points([q(-0.10)], r)[0]
    assert p.sell < 0


def test_zonneplan_negative_quarter_stays_negative(table):
    """Zonneplan: a negative market price gives a negative compensation in that quarter."""
    r = resolve_rates(table, "zonneplan", DAY)
    assert r.export_min_supply_skip_negative is True
    s = datetime(2027, 3, 1, 23, tzinfo=timezone.utc)  # night: no Zonnebonus
    p = price_points([MarketPrice(s, s + timedelta(minutes=15), -0.005)], r, lambda _: False)[0]
    assert p.sell == pytest.approx(-0.005, abs=SUM_TOLERANCE)
