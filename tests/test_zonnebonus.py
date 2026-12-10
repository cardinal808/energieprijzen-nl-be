"""Zonnebonus met vaste uren per maand, jaargrens en batterij (kern 0.14.0).

Budget Thuis, actievoorwaarden ZonneBonus van 20 oktober 2026.
"""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from conftest import DATA
from energieprijzen_core.contract import SUM_TOLERANCE, MarketPrice
from energieprijzen_core.pricing import (
    bonus_count_from,
    in_bonus_hours,
    price_points,
    resolve_rates,
    sell_battery,
    sell_in_saldo,
)
from energieprijzen_core.tariff_table import load_table

TZ = ZoneInfo("Europe/Amsterdam")
USER = {"markup_import": 0.02}


@pytest.fixture(scope="module")
def table():
    return load_table(DATA)


@pytest.fixture(scope="module")
def rates(table):
    return resolve_rates(table, "budget_thuis", date(2027, 1, 5), USER)


def hour(y, m, d, h, price):
    s = datetime(y, m, d, h, tzinfo=TZ).astimezone(timezone.utc)
    return MarketPrice(s, s + timedelta(hours=1), price)


def test_rates_from_table(rates):
    assert rates.bonus_window == "monthly_hours"
    assert len(rates.bonus_hours) == 12
    assert rates.bonus_hours[0] == (9 * 60, 17 * 60)  # januari 09:00-17:00
    assert rates.bonus_hours[5] == (5 * 60, 22 * 60)  # juni 05:00-22:00
    assert rates.bonus_kwh_year == 5000
    assert rates.bonus_year == "delivery_year"
    assert rates.bonus_from == date(2027, 1, 1)
    assert rates.bonus_battery is False


@pytest.mark.parametrize(
    "when,inside",
    [
        ((2027, 1, 5, 8, 45), False),  # zon op, maar voor 09:00
        ((2027, 1, 5, 9, 0), True),
        ((2027, 1, 5, 16, 45), True),
        ((2027, 1, 5, 17, 0), False),  # tot, niet tot en met
        ((2027, 6, 21, 5, 0), True),
        ((2027, 6, 21, 21, 45), True),
        ((2027, 6, 21, 22, 0), False),
        ((2027, 4, 1, 20, 30), True),  # april tot 21:00, zomertijd
    ],
)
def test_in_bonus_hours(rates, when, inside):
    y, m, d, h, mi = when
    start = datetime(y, m, d, h, mi, tzinfo=TZ).astimezone(timezone.utc)
    assert in_bonus_hours(rates, start) is inside


def test_examples_from_conditions(rates):
    """Voorbeelden uit de voorwaarden en van de gebruiker: 10 ct -> 3 ct, 25 ct -> 6 ct."""
    for price, bonus in ((0.10, 0.03), (0.25, 0.06), (0.20, 0.06), (0.0, 0.0), (-0.05, 0.0)):
        pts = price_points([hour(2027, 1, 5, 12, price)], rates)
        assert pts[0].sell_parts.bonus == pytest.approx(bonus, abs=SUM_TOLERANCE)
        assert pts[0].sell == pytest.approx(price + bonus, abs=SUM_TOLERANCE)


def test_no_daylight_callback_needed_and_outside_window(rates):
    pts = price_points([hour(2027, 1, 5, 8, 0.10), hour(2027, 1, 5, 17, 0.10)], rates)
    assert all(p.sell_parts.bonus == 0.0 for p in pts)
    assert len(pts) == 8  # per kwartier


def test_yearly_cap(rates):
    m = [hour(2027, 1, 5, 12, 0.10)]
    assert price_points(m, rates, bonus_used_kwh=4999.9)[0].sell_parts.bonus == pytest.approx(0.03)
    assert price_points(m, rates, bonus_used_kwh=5000)[0].sell_parts.bonus == 0.0
    assert price_points(m, rates, bonus_used_kwh=5000)[0].sell == pytest.approx(0.10)
    assert price_points(m, rates)[0].sell_parts.bonus == pytest.approx(0.03)  # onbekend: telt mee


def test_battery_export_without_bonus(rates):
    p = price_points([hour(2027, 1, 5, 12, 0.10)], rates)[0]
    assert p.sell == pytest.approx(0.13)
    assert sell_battery(p, rates) == pytest.approx(0.10)


def test_battery_with_other_supplier_keeps_bonus(table):
    r = resolve_rates(table, "zonneplan", date(2027, 1, 5))
    p = price_points([hour(2027, 1, 5, 12, 0.10)], r, lambda _s: True)[0]
    assert r.bonus_battery is True
    assert sell_battery(p, r) == p.sell


@pytest.mark.parametrize(
    "contract_start,on,expected",
    [
        (date(2026, 3, 15), date(2027, 1, 5), date(2027, 1, 1)),  # voor de introductie: vanaf 1-1-2027
        (date(2026, 3, 15), date(2027, 3, 14), date(2027, 1, 1)),
        (date(2026, 3, 15), date(2027, 3, 15), date(2027, 3, 15)),  # nieuw leveringsjaar
        (date(2026, 3, 15), date(2028, 2, 1), date(2027, 3, 15)),
        (date(2027, 6, 1), date(2027, 8, 1), date(2027, 6, 1)),
        (date(2024, 2, 29), date(2027, 3, 1), date(2027, 2, 28)),
    ],
)
def test_bonus_count_from(rates, contract_start, on, expected):
    assert bonus_count_from(rates, on, contract_start) == expected


def test_bonus_count_from_needs_contract_start(rates):
    with pytest.raises(ValueError):
        bonus_count_from(rates, date(2027, 1, 5))


def test_no_cap_no_count(table):
    r = resolve_rates(table, "zonneplan", date(2027, 1, 5))
    assert bonus_count_from(r, date(2027, 1, 5)) is None


def test_2026_has_no_bonus(table):
    r = resolve_rates(table, "budget_thuis", date(2026, 12, 15), USER)
    assert r.solar_bonus == 0.0 and r.bonus_hours is None and r.bonus_kwh_year is None
    p = price_points([hour(2026, 12, 15, 12, 0.10)], r)[0]
    assert p.sell == pytest.approx(0.10)
    assert sell_in_saldo(p, r) is not None
