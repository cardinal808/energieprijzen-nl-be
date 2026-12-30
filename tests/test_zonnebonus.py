"""Zonnebonus met vaste uren per maand, jaargrens en batterij (kern 0.14.0).

Budget Thuis, actievoorwaarden ZonneBonus van 20 oktober 2026.
"""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from conftest import DATA
from energieprijzen_core.contract import SUM_TOLERANCE, MarketPrice
from energieprijzen_core.pricing import (
    bonus_cap_eur,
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
        # per quarter the market price may be negative; the month rule is separate (0.21.0).
        # 0.23.0: at 0 or more the legal 50% of (market + supply margin) holds
        expect = price + bonus
        if price >= 0:
            expect = max(expect, 0.5 * (price + rates.markup_import))
        assert pts[0].sell == pytest.approx(expect, abs=SUM_TOLERANCE)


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
    r = resolve_rates(table, "tibber", date(2027, 1, 5))
    assert bonus_count_from(r, date(2027, 1, 5)) is None


def test_2026_has_no_bonus(table):
    r = resolve_rates(table, "budget_thuis", date(2026, 12, 15), USER)
    assert r.solar_bonus == 0.0 and r.bonus_hours is None and r.bonus_kwh_year is None
    p = price_points([hour(2026, 12, 15, 12, 0.10)], r)[0]
    assert p.sell == pytest.approx(0.10)
    assert sell_in_saldo(p, r) is not None


# ---------------------------------------------------------------- kern 0.15.0


def test_zonneplan_calendar_year_cap(table):
    r = resolve_rates(table, "zonneplan", date(2027, 3, 1))
    assert r.bonus_kwh_year == 7500 and r.bonus_year == "calendar_year"
    assert r.bonus_battery is True  # alleen de eigen Zonneplan-batterij is uitgesloten
    assert bonus_count_from(r, date(2027, 3, 1)) == date(2027, 1, 1)
    m = [hour(2027, 3, 1, 12, 0.10)]
    sun = lambda _s: True
    assert price_points(m, r, sun, bonus_used_kwh=7499)[0].sell_parts.bonus > 0
    assert price_points(m, r, sun, bonus_used_kwh=7500)[0].sell_parts.bonus == 0.0


def test_zonneplan_bonus_when_market_plus_markup_positive(table):
    """Bonus zolang marktprijs + vergoeding (0,0165 vanaf 2027) positief is."""
    r = resolve_rates(table, "zonneplan", date(2027, 3, 1))
    sun = lambda _s: True
    p = price_points([hour(2027, 3, 1, 12, -0.01)], r, sun)[0]
    # 0.21.0: the 0,0165 is part of the Zonnebonus (in sell_parts.bonus, markup 0)
    assert p.sell_parts.markup == 0.0
    assert p.sell_parts.bonus == pytest.approx(0.0165 + 0.1 * (-0.01 + 0.0165), abs=SUM_TOLERANCE)
    q = price_points([hour(2027, 3, 1, 12, -0.03)], r, sun)[0]
    # market + 0,0165 negative: no 10 %, but the inkoopvergoeding part still counts
    assert q.sell_parts.bonus == pytest.approx(0.0165, abs=SUM_TOLERANCE)
    assert q.sell == pytest.approx(-0.03 + 0.0165, abs=SUM_TOLERANCE)


@pytest.fixture(scope="module")
def ne2027(table):
    return resolve_rates(table, "nextenergy", date(2027, 1, 5), {"markup_export": 0.0})


def test_nextenergy_2027(ne2027):
    r = ne2027
    assert r.solar_bonus == 0.5 and r.bonus_window == "monthly_hours"
    assert all(h == (360, 1320) for h in r.bonus_hours)  # 06:00-22:00 elke maand
    assert r.bonus_kwh_year is None and r.bonus_eur_year == 75.0
    assert r.bonus_year == "delivery_year"
    assert r.bonus_battery is False and r.bonus_battery_household is False
    p = price_points([hour(2027, 1, 5, 12, 0.06)], r)[0]
    assert p.sell_parts.bonus == pytest.approx(0.03)  # 6 ct wordt 9 ct
    assert price_points([hour(2027, 1, 5, 5, 0.06)], r)[0].sell_parts.bonus == 0.0
    assert price_points([hour(2027, 1, 5, 22, 0.06)], r)[0].sell_parts.bonus == 0.0


def test_nextenergy_money_cap(ne2027):
    m = [hour(2027, 1, 5, 12, 0.06)]
    assert price_points(m, ne2027, bonus_used_eur=74.99)[0].sell_parts.bonus == pytest.approx(0.03)
    assert price_points(m, ne2027, bonus_used_eur=75)[0].sell_parts.bonus == 0.0
    assert price_points(m, ne2027, bonus_used_kwh=99999)[0].sell_parts.bonus == pytest.approx(0.03)


def test_nextenergy_household_with_battery_gets_no_bonus(ne2027):
    m = [hour(2027, 1, 5, 12, 0.06)]
    assert price_points(m, ne2027, has_battery=True)[0].sell_parts.bonus == 0.0
    assert price_points(m, ne2027, has_battery=False)[0].sell_parts.bonus == pytest.approx(0.03)
    assert price_points(m, ne2027)[0].sell_parts.bonus == pytest.approx(0.03)


def test_nextenergy_2026_kwh_cap(table):
    r = resolve_rates(table, "nextenergy", date(2026, 12, 15), {"markup_export": 0.0})
    assert r.bonus_kwh_year == 6000 and r.bonus_eur_year is None
    m = [hour(2026, 12, 15, 12, 0.06)]
    assert price_points(m, r, bonus_used_kwh=6000)[0].sell_parts.bonus == 0.0
    # Regeling liep al voor de tabel: tellen vanaf het begin van het contractjaar.
    assert bonus_count_from(r, date(2026, 12, 15), date(2026, 5, 1)) == date(2026, 5, 1)


def test_nextenergy_money_cap_pro_rata(ne2027):
    """Contractjaar 1-5-2026 t/m 30-4-2027: het eurodeel geldt vanaf 1-1-2027, naar rato."""
    start = date(2026, 5, 1)
    assert bonus_count_from(ne2027, date(2027, 1, 5), start) == date(2027, 1, 1)
    cap = bonus_cap_eur(ne2027, date(2027, 1, 5), start)
    assert cap == pytest.approx(75 * 120 / 365)  # 1-1 t/m 30-4-2027 = 120 dagen
    assert bonus_cap_eur(ne2027, date(2027, 6, 1), start) == 75.0  # volgend contractjaar heel
    m = [hour(2027, 1, 5, 12, 0.06)]
    assert price_points(m, ne2027, bonus_used_eur=25, contract_start=start)[0].sell_parts.bonus == 0.0
    assert price_points(m, ne2027, bonus_used_eur=24, contract_start=start)[0].sell_parts.bonus > 0
    assert price_points(m, ne2027, bonus_used_eur=25)[0].sell_parts.bonus > 0  # zonder startdatum: volle grens


def test_budget_unchanged_by_household_rule(rates):
    """Budget Thuis sluit alleen batterij-teruglevering uit, niet het hele huishouden."""
    p = price_points([hour(2027, 1, 5, 12, 0.10)], rates, has_battery=True)[0]
    assert p.sell_parts.bonus == pytest.approx(0.03)


# ---------------------------------------------------------------- kern 0.16.0: opties (V16)

from energieprijzen_core.pricing import available_options  # noqa: E402

FRANK_USER = {"markup_export": 0.0}


def test_frank_offers_slim_terugleveren(table):
    opts = available_options(table, "frank_energie", date(2027, 1, 5))
    assert [o["id"] for o in opts] == ["slim_terugleveren"]
    assert opts[0]["label"] == "Slim Terugleveren"
    assert opts[0]["fields"]["solar_bonus"]["value"] == 0.15
    assert available_options(table, "tibber", date(2027, 1, 5)) == []
    assert available_options(table, "bestaat_niet", date(2027, 1, 5)) == []


def test_frank_without_option_has_no_bonus(table):
    r = resolve_rates(table, "frank_energie", date(2027, 1, 5), FRANK_USER)
    assert r.solar_bonus == 0.0 and r.options == ()
    p = price_points([hour(2027, 1, 5, 12, 0.10)], r)[0]
    assert p.sell == pytest.approx(0.10)


def test_frank_slim_terugleveren(table):
    r = resolve_rates(table, "frank_energie", date(2027, 1, 5), FRANK_USER, options=["slim_terugleveren"])
    assert r.options == ("slim_terugleveren",) and r.options_unavailable == ()
    assert r.solar_bonus == 0.15 and r.bonus_window == "daylight"
    assert r.bonus_kwh_year == 7500 and r.bonus_year == "calendar_year"
    assert r.bonus_battery is False and r.bonus_vat is True
    sun = lambda _s: True
    p = price_points([hour(2027, 1, 5, 12, 0.10)], r, sun)[0]
    # 15% van 0,10 plus 21% btw over de bonus
    assert p.sell_parts.bonus == pytest.approx(0.015 * 1.21, abs=SUM_TOLERANCE)
    assert sell_battery(p, r) == pytest.approx(0.10)
    night = price_points([hour(2027, 1, 5, 12, 0.10)], r, lambda _s: False)[0]
    assert night.sell_parts.bonus == 0.0
    neg = price_points([hour(2027, 1, 5, 12, -0.01)], r, sun)[0]
    assert neg.sell_parts.bonus == 0.0
    assert price_points([hour(2027, 1, 5, 12, 0.10)], r, sun, bonus_used_kwh=7500)[0].sell_parts.bonus == 0.0
    assert bonus_count_from(r, date(2027, 5, 1)) == date(2027, 1, 1)


def test_frank_bonus_within_saldering(table):
    """Binnen en buiten het saldeerbereik (gebruiksvoorwaarden)."""
    r = resolve_rates(table, "frank_energie", date(2026, 12, 15), FRANK_USER, options=["slim_terugleveren"])
    p = price_points([hour(2026, 12, 15, 12, 0.10)], r, lambda _s: True)[0]
    plain = resolve_rates(table, "frank_energie", date(2026, 12, 15), FRANK_USER)
    q = price_points([hour(2026, 12, 15, 12, 0.10)], plain, lambda _s: True)[0]
    assert sell_in_saldo(p, r) - sell_in_saldo(q, plain) == pytest.approx(0.015 * 1.21, abs=SUM_TOLERANCE)


def test_unknown_option_is_skipped(table):
    r = resolve_rates(table, "tibber", date(2027, 1, 5), options=["slim_terugleveren"])
    assert r.options == () and r.options_unavailable == ("slim_terugleveren",)
    assert r.solar_bonus == 0.0


def test_frank_kwartier_has_same_option(table):
    a = available_options(table, "frank_energie", date(2027, 1, 5))
    b = available_options(table, "frank_energie_kwartier", date(2027, 1, 5))
    assert a == b


def test_anwb_2027_markup_with_and_without_export(table):
    """ANWB lowers the purchase costs per 1-1-2027: 0,017 with export, 0,015 without (option)."""
    day = date(2027, 1, 10)
    r = resolve_rates(table, "anwb_energie", day)
    assert r.markup_import == pytest.approx(0.017 / 1.21)
    assert r.markup_export == 0.0
    assert [o["id"] for o in available_options(table, "anwb_energie", day)] == ["zonder_teruglevering"]
    r = resolve_rates(table, "anwb_energie", day, options=["zonder_teruglevering"])
    assert r.markup_import == pytest.approx(0.015 / 1.21)
    old = resolve_rates(table, "anwb_energie", date(2026, 12, 20))
    assert old.markup_import == pytest.approx(0.018 / 1.21)
