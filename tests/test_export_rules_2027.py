"""Kern 0.21.0: export rules from 2027 (VERZOEK Zonneplan, ZEPHYR #884).

- Zonneplan: the purchase fee (0,0165) is part of the Zonnebonus: only in
  daylight, under 7.500 kWh/year, not for battery export.
- At least 50 % of the bare supply price per quarter when the market price
  is 0 or higher (Zonneplan, NextEnergy).
- Legal monthly floor (Energiewet art. 2.34 lid 7): the weighted monthly mean
  of the gross compensation is not negative (all NL suppliers from 2027).
"""

import copy
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from conftest import DATA
from energieprijzen_core.contract import SUM_TOLERANCE, MarketPrice
from energieprijzen_core.pricing import export_month_correction, price_points, resolve_rates, sell_battery
from energieprijzen_core.tariff_table import load_table

TZ = ZoneInfo("Europe/Amsterdam")
ZP_IMPORT = 0.02 / 1.21  # Zonneplan inkoopvergoeding excl. btw (0,0165 rounded)
SUN = lambda _s: True  # noqa: E731
DARK = lambda _s: False  # noqa: E731


@pytest.fixture(scope="module")
def table():
    return load_table(DATA)


def without_law_ratio(table):
    """The table without the legal 50% (0.23.0), to test the other rules on their own."""
    t = copy.deepcopy(table)
    del t["countries"]["NL"]["export_supply_ratio_floor"]
    return t


def q(y, m, d, hh, price, mm=0):
    s = datetime(y, m, d, hh, mm, tzinfo=TZ).astimezone(timezone.utc)
    return MarketPrice(s, s + timedelta(minutes=15), price)


@pytest.fixture(scope="module")
def zp(table):
    return resolve_rates(table, "zonneplan", date(2027, 3, 1))


def sell(rates, price, daylight=SUN, **kw):
    return price_points([q(2027, 3, 1, 12, price)], rates, daylight, **kw)[0]


# --- 1. purchase fee is part of the Zonnebonus --------------------------------


def test_zonneplan_rates(zp):
    assert zp.bonus_markup is True
    assert zp.markup_export == pytest.approx(0.0165)
    assert zp.export_min_supply_ratio == 0.5
    assert zp.export_month_floor == 0.0
    assert zp.export_vat is False


def test_daylight_market_plus_fee_plus_ten_percent(zp):
    p = sell(zp, 0.06)
    assert p.sell_parts.markup == 0.0
    assert p.sell_parts.bonus == pytest.approx(0.0165 + 0.1 * 0.0765, abs=SUM_TOLERANCE)
    assert p.sell == pytest.approx(0.0765 * 1.1, abs=SUM_TOLERANCE)


def test_night_market_only(zp):
    p = sell(zp, 0.06, DARK)
    assert p.sell_parts.bonus == 0.0 and p.sell == pytest.approx(0.06, abs=SUM_TOLERANCE)


def test_above_yearly_cap_market_only(zp):
    p = sell(zp, 0.06, bonus_used_kwh=7500)
    assert p.sell == pytest.approx(0.06, abs=SUM_TOLERANCE)
    p = sell(zp, 0.06, bonus_used_kwh=7499)
    assert p.sell == pytest.approx(0.0765 * 1.1, abs=SUM_TOLERANCE)


def test_negative_market_in_daylight_fee_without_ten_percent(zp):
    p = sell(zp, -0.03)  # -0,03 + 0,0165 < 0: no 10 %, the fee still counts
    assert p.sell_parts.bonus == pytest.approx(0.0165, abs=SUM_TOLERANCE)
    assert p.sell == pytest.approx(-0.0135, abs=SUM_TOLERANCE)


def test_battery_export_without_zonnebonus(table):
    t = __import__("copy").deepcopy(table)
    per = [x for x in t["suppliers"]["zonneplan"]["contracts"]["dynamic"]["periods"] if x["from"] == "2027-01-01"][0]
    per["solar_bonus_battery"] = False  # as for the Zonneplan home battery
    r = resolve_rates(t, "zonneplan", date(2027, 3, 1))
    p = sell(r, 0.06)
    assert sell_battery(p, r) == pytest.approx(0.06, abs=SUM_TOLERANCE)  # no fee, no 10 %
    low = sell(r, 0.005)
    assert sell_battery(low, r) == pytest.approx(0.5 * (0.005 + ZP_IMPORT), abs=SUM_TOLERANCE)  # floor holds


# --- 2. at least 50 % of the bare supply price per quarter --------------------


@pytest.mark.parametrize("price", [0.0, 0.005, 0.01, 0.016])
def test_floor_binds_at_night_for_low_prices(zp, price):
    p = sell(zp, price, DARK)
    assert p.sell == pytest.approx(0.5 * (price + ZP_IMPORT), abs=SUM_TOLERANCE)


def test_floor_not_below_market(zp):
    assert sell(zp, 0.05, DARK).sell == pytest.approx(0.05, abs=SUM_TOLERANCE)


@pytest.mark.parametrize("price", [-0.001, -0.03])
def test_no_floor_for_negative_market(zp, price):
    # 'je terugleververgoeding in een kwartier negatief is als de beursprijs negatief is'
    assert sell(zp, price, DARK).sell == pytest.approx(price, abs=SUM_TOLERANCE)


def test_floor_never_binds_inside_zonnebonus(zp):
    for price in (0.0, 0.005, 0.01, 0.05):
        p = sell(zp, price)
        assert p.sell_parts.markup == 0.0
        assert p.sell >= 0.5 * (price + ZP_IMPORT)


def test_nextenergy_floor_per_hour(table):
    r = resolve_rates(table, "nextenergy", date(2027, 3, 1))
    assert r.export_min_supply_ratio == 0.5
    mi = 0.021 / 1.21
    pts = price_points([q(2027, 3, 1, 3, 0.005, mm) for mm in (0, 15, 30, 45)], r)
    assert pts[0].sell == pytest.approx(0.5 * (0.005 + mi), abs=SUM_TOLERANCE)
    # 50 % Zonnebonus on 6 ct already gives 9 ct: no floor
    assert price_points([q(2027, 3, 1, 12, 0.06)], r)[0].sell == pytest.approx(0.09, abs=SUM_TOLERANCE)


def test_law_ratio_is_the_default_for_every_supplier(table):
    """0.23.0: the 50% is law for every NL contract 2027-2029, tested per month."""
    r = resolve_rates(table, "tibber", date(2027, 3, 1))
    assert r.export_month_supply_ratio == 0.5 and r.export_min_supply_ratio is None
    # per quarter Tibber pays the plain market price (Tibber Magazine 28-12-2026)
    assert price_points([q(2027, 3, 1, 3, 0.005)], r)[0].sell == pytest.approx(0.005, abs=SUM_TOLERANCE)
    assert resolve_rates(table, "tibber", date(2026, 12, 31)).export_month_supply_ratio is None
    assert resolve_rates(table, "tibber", date(2030, 1, 1)).export_month_supply_ratio is None
    # a supplier with its own per-quarter method keeps it, without the month test
    zp = resolve_rates(table, "zonneplan", date(2027, 3, 1))
    assert zp.export_min_supply_ratio == 0.5 and zp.export_month_supply_ratio is None


def test_tibber_sales_fee_ends_2027(table):
    assert resolve_rates(table, "tibber", date(2026, 12, 20)).markup_export == pytest.approx(-0.018)
    assert resolve_rates(table, "tibber", date(2027, 1, 1)).markup_export == 0.0


# --- 3. legal monthly floor -----------------------------------------------------


def month(y, m, prices):
    """Quarters of one local month, cycling through ``prices``."""
    s = datetime(y, m, 1, tzinfo=TZ)
    e = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=TZ)
    out, i, cur = [], 0, s.astimezone(timezone.utc)
    end = e.astimezone(timezone.utc)
    while cur < end:
        out.append(MarketPrice(cur, cur + timedelta(minutes=15), prices[i % len(prices)]))
        cur += timedelta(minutes=15)
        i += 1
    return out


def test_month_floor_from_2027_only(table):
    assert resolve_rates(table, "eneco", date(2026, 12, 20)).export_month_floor is None
    assert resolve_rates(table, "eneco", date(2027, 1, 1)).export_month_floor == 0.0


def test_negative_month_is_lifted_to_zero(table):
    r = resolve_rates(without_law_ratio(table), "tibber", date(2027, 1, 1))  # month rule alone
    pts = price_points(month(2027, 1, [-0.02, 0.01]), r)
    kwh = [1.0] * len(pts)
    corr = export_month_correction(pts, kwh, r)
    # mean -0.005 over 2976 quarters of 1 kWh
    assert corr == pytest.approx(0.005 * len(pts), abs=1e-6)
    assert sum(p.sell * e for p, e in zip(pts, kwh)) + corr == pytest.approx(0.0, abs=1e-6)


def test_positive_month_no_correction(table):
    r = resolve_rates(without_law_ratio(table), "tibber", date(2027, 1, 1))
    pts = price_points(month(2027, 1, [-0.02, 0.03]), r)
    assert export_month_correction(pts, [1.0] * len(pts), r) == 0.0


def test_weighted_by_kwh(table):
    r = resolve_rates(without_law_ratio(table), "tibber", date(2027, 1, 1))
    pts = price_points(month(2027, 1, [-0.02, 0.03]), r)
    kwh = [3.0 if p.market < 0 else 1.0 for p in pts]  # most export when negative
    n = len(pts) // 2
    assert export_month_correction(pts, kwh, r) == pytest.approx(n * (3 * 0.02 - 0.03), abs=1e-6)


def test_sales_fee_is_not_part_of_the_compensation(table):
    # Eneco: market 0,01, sales fee 2,24 ct -> net negative, but the compensation (market) is positive
    r = resolve_rates(without_law_ratio(table), "eneco", date(2027, 1, 1), {"markup_import": 0.02})
    pts = price_points(month(2027, 1, [0.01]), r)
    assert pts[0].sell < 0
    assert export_month_correction(pts, [1.0] * len(pts), r) == 0.0


def test_month_correction_input_checks(table):
    r = resolve_rates(table, "tibber", date(2027, 1, 1))
    pts = price_points(month(2027, 1, [0.01]), r)
    with pytest.raises(ValueError):
        export_month_correction(pts, [1.0], r)
    feb = price_points(month(2027, 2, [0.01]), r)
    with pytest.raises(ValueError):
        export_month_correction(pts[-1:] + feb[:1], [1.0, 1.0], r)
    assert export_month_correction([], [], r) == 0.0


def test_no_correction_before_2027(table):
    r = resolve_rates(table, "tibber", date(2026, 12, 1))
    pts = price_points(month(2026, 12, [-0.05]), r)
    assert export_month_correction(pts, [1.0] * len(pts), r) == 0.0


def test_min_core(table):
    from energieprijzen_core.tariff_table import _version

    assert _version(table["min_core"]) >= (0, 21, 0)
