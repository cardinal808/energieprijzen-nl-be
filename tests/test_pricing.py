"""NL all-in prices per supplier: one known test day per supplier in the core.

Market prices are made up; expected values follow the documented rules.
"""

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from conftest import DATA

from energieprijzen_core.contract import SUM_TOLERANCE
from energieprijzen_core.contract import MarketPrice
from energieprijzen_core.pricing import price_points, resolve_rates, sell_in_saldo, to_hourly
from energieprijzen_core.tariff_table import ValueMissing, load_table

UTC = timezone.utc
T0 = datetime(2026, 12, 1, 11, 0, tzinfo=UTC)
DAY = date(2026, 12, 1)
EB = 0.09161
VAT = 0.21


DAY_ALL = lambda _start: True  # noqa: E731
NIGHT_ALL = lambda _start: False  # noqa: E731


def quarters(*prices):
    return [
        MarketPrice(T0 + timedelta(minutes=15 * i), T0 + timedelta(minutes=15 * (i + 1)), p)
        for i, p in enumerate(prices)
    ]


@pytest.fixture(scope="module")
def table():
    return load_table(DATA)


def test_zonneplan_day(table):
    rates = resolve_rates(table, "zonneplan", DAY)
    pts = price_points(quarters(0.10, -0.05), rates, DAY_ALL)
    markup = 0.02 / 1.21
    assert pts[0].buy == pytest.approx((0.10 + markup + EB) * 1.21, abs=SUM_TOLERANCE)
    # sell: market + 0.02 + 10% of (market + 0.02) when market > 0
    assert pts[0].sell == pytest.approx(0.10 + 0.02 + 0.1 * 0.12, abs=SUM_TOLERANCE)
    # negative market: no bonus, buy still includes energy tax
    assert pts[1].sell == pytest.approx(-0.05 + 0.02, abs=SUM_TOLERANCE)
    assert pts[1].buy == pytest.approx((-0.05 + markup + EB) * 1.21, abs=SUM_TOLERANCE)
    assert rates.saldering is True
    # within netting: buy value plus the bonus (R2)
    assert sell_in_saldo(pts[0], rates) == pytest.approx(pts[0].buy + 0.1 * 0.12, abs=SUM_TOLERANCE)


def test_zonneplan_2027_export_vat(table):
    rates = resolve_rates(table, "zonneplan", date(2027, 1, 5))
    pts = price_points(quarters(0.10), rates, DAY_ALL)
    assert rates.saldering is False
    assert rates.energy_tax == pytest.approx(0.08802)
    # Since 18-12-2026: Zonneplan pays no VAT on export from 2027 (own page,
    # 27-10-2026); markup 0,0165 excl. btw, 10% bonus over (market + markup).
    assert rates.export_vat is False and rates.export_vat_known is True
    assert pts[0].sell == pytest.approx(0.10 + 0.0165 + 0.1 * 0.1165, abs=SUM_TOLERANCE)
    assert sell_in_saldo(pts[0], rates) is None


def test_anwb_day_hourly(table):
    rates = resolve_rates(table, "anwb_energie", DAY)
    pts = price_points(quarters(0.08, 0.10, 0.12, 0.14), rates)
    assert len(pts) == 4
    avg = (0.08 + 0.10 + 0.12 + 0.14) / 4
    assert [p.market for p in pts] == pytest.approx([avg] * 4)
    assert pts[0].buy == pytest.approx((avg + 0.018 / 1.21 + EB) * 1.21, abs=SUM_TOLERANCE)
    assert pts[0].sell == pytest.approx(avg, abs=SUM_TOLERANCE)


def test_energyzero_source_excl_vat(table):
    rates = resolve_rates(table, "energyzero", DAY, {"markup_export": -0.02})
    pts = price_points(quarters(0.10), rates)
    assert pts[0].buy == pytest.approx((0.10 + 0.028 + EB) * 1.21, abs=SUM_TOLERANCE)
    assert pts[0].sell == pytest.approx(0.08, abs=SUM_TOLERANCE)


def test_energyzero_export_from_table(table):
    rates = resolve_rates(table, "energyzero", DAY)
    pts = price_points(quarters(0.10), rates)
    assert pts[0].sell == pytest.approx(0.10 - 0.02242, abs=SUM_TOLERANCE)


def test_delta_consumer_folder(table):
    rates = resolve_rates(table, "delta_energie", DAY)
    assert rates.markup_import == pytest.approx(0.012548 / 1.21)
    pts = price_points(quarters(0.08, 0.10, 0.12, 0.14), rates)
    avg = (0.08 + 0.10 + 0.12 + 0.14) / 4
    assert pts[0].buy == pytest.approx((avg + 0.012548 / 1.21 + EB) * 1.21, abs=SUM_TOLERANCE)
    # teruglevering = beursprijs, buiten saldering zonder btw
    assert pts[0].sell == pytest.approx(avg, abs=SUM_TOLERANCE)


def test_null_markups_need_user_values(table):
    with pytest.raises(ValueMissing):
        resolve_rates(table, "custom", DAY)
    rates = resolve_rates(table, "custom", DAY, {"markup_import": 0.02, "markup_export": -0.0218})
    pts = price_points(quarters(0.10, 0.10, 0.10, 0.10), rates)
    assert pts[0].buy == pytest.approx((0.10 + 0.02 + EB) * 1.21, abs=SUM_TOLERANCE)
    assert pts[0].sell == pytest.approx(0.10 - 0.0218, abs=SUM_TOLERANCE)
    # user values are not table values: only VAT and energy tax count as tariff meta
    assert len(rates.meta) == 2


def test_energiedirect_from_own_site(table):
    # verkoopvergoeding is not published: only sell is missing
    assert resolve_rates(table, "energiedirect", DAY).missing == ("markup_export",)
    rates = resolve_rates(table, "energiedirect", DAY, {"markup_export": -0.02})
    assert rates.resolution_minutes == 60
    # tariefopbouw 30-11-2026 19:00: beursprijs 0,25938 incl. btw -> 0,39073
    pts = price_points(quarters(*[0.25938 / 1.21] * 4), rates)
    assert pts[0].buy == pytest.approx(0.39073, abs=2e-5)
    # within netting the inkoopvergoeding comes back (same tariff as afname)
    assert sell_in_saldo(pts[0], rates) == pytest.approx(pts[0].buy, abs=SUM_TOLERANCE)


def test_user_value_overrides_table(table):
    rates = resolve_rates(table, "zonneplan", DAY, {"markup_import": 0.01})
    assert rates.markup_import == pytest.approx(0.01)


def test_custom_supplier(table):
    rates = resolve_rates(table, "custom", DAY, {"markup_import": 0.02, "markup_export": 0.0})
    assert rates.resolution_minutes == 15
    with pytest.raises(ValueMissing):  # no import markup: no price at all
        resolve_rates(table, "custom", DAY, {"markup_export": 0.0})
    # no export markup: buy is known, sell is not
    rates = resolve_rates(table, "custom", DAY, {"markup_import": 0.02})
    assert rates.missing == ("markup_export",)
    pts = price_points(quarters(0.10), rates)
    assert pts[0].buy == pytest.approx((0.10 + 0.02 + EB) * 1.21, abs=SUM_TOLERANCE)
    assert pts[0].sell is None
    assert pts[0].as_dict()["sell_parts"] is None
    # within netting the value does not need the export markup
    assert sell_in_saldo(pts[0], rates) == pytest.approx(pts[0].buy, abs=SUM_TOLERANCE)


def test_parts_add_up(table):
    rates = resolve_rates(table, "zonneplan", DAY)
    for p in price_points(quarters(0.3, 0.0, -0.4), rates, DAY_ALL):
        bp, sp = p.buy_parts, p.sell_parts
        assert p.buy == pytest.approx(
            p.market + bp.markup + bp.energy_tax + bp.network + bp.levies + bp.vat
        )
        assert p.sell == pytest.approx(p.market + sp.markup + sp.energy_tax + sp.vat + sp.bonus)


def test_to_hourly_keeps_hours():
    hour = [MarketPrice(T0, T0 + timedelta(hours=1), 0.2)]
    assert to_hourly(hour) == hour


def test_zonneplan_bonus_only_in_daylight(table):
    rates = resolve_rates(table, "zonneplan", DAY)
    assert rates.bonus_window == "daylight"
    night = price_points(quarters(0.10), rates, NIGHT_ALL)
    assert night[0].sell == pytest.approx(0.10 + 0.02, abs=SUM_TOLERANCE)
    assert sell_in_saldo(night[0], rates) == pytest.approx(night[0].buy, abs=SUM_TOLERANCE)
    with pytest.raises(ValueError):
        price_points(quarters(0.10), rates)


def test_daylight_per_quarter_for_hourly_supplier(table):
    rates = resolve_rates(
        table, "custom", DAY, {"markup_import": 0.02, "markup_export": 0.0}
    )
    rates = type(rates)(**{**rates.__dict__, "resolution_minutes": 60, "solar_bonus": 0.1, "bonus_window": "daylight"})
    pts = price_points(quarters(0.1, 0.1, 0.1, 0.1), rates, lambda s: s >= T0 + timedelta(minutes=30))
    assert [p.sell_parts.bonus for p in pts] == pytest.approx([0.0, 0.0, 0.01, 0.01])


def test_saldo_default_returns_import_markup(table):
    # ANWB: 0,018 inkoopvergoeding, teruglevering buiten saldering zonder opslag;
    # binnen saldering komt de inkoopvergoeding terug, dus gelijk aan buy.
    rates = resolve_rates(table, "anwb_energie", DAY)
    pts = price_points(quarters(0.10, 0.10, 0.10, 0.10), rates)
    assert sell_in_saldo(pts[0], rates) == pytest.approx(pts[0].buy, abs=SUM_TOLERANCE)


def test_saldo_own_markup_within_netting(table):
    user = {"markup_import": 0.02, "markup_export": -0.0218, "markup_export_in_saldo": -0.018}
    rates = resolve_rates(table, "custom", DAY, user)
    pts = price_points(quarters(0.10), rates)
    expected = (0.10 - 0.018 + EB) * 1.21
    assert sell_in_saldo(pts[0], rates) == pytest.approx(expected, abs=SUM_TOLERANCE)
    assert sell_in_saldo(pts[0], rates) != pytest.approx(pts[0].buy)


def test_saldo_markup_from_table(table):
    t = json.loads(json.dumps(table))
    period = t["suppliers"]["anwb_energie"]["contracts"]["dynamic"]["periods"][0]  # the 2026 period (DAY is in 2026)
    period["markup_export_in_saldo"] = {
        "value": -0.01, "unit": "EUR/kWh", "source": "test", "checked": "2026-11-30",
        "verified": False, "source_incl_vat": False,
    }
    rates = resolve_rates(t, "anwb_energie", DAY)
    pts = price_points(quarters(0.10), rates)
    assert sell_in_saldo(pts[0], rates) == pytest.approx((0.10 - 0.01 + EB) * 1.21, abs=SUM_TOLERANCE)
    # user value wins over the table
    rates = resolve_rates(t, "anwb_energie", DAY, {"markup_export_in_saldo": 0.01})
    assert rates.markup_export_in_saldo == pytest.approx(0.01)


def test_nextenergy_import_from_own_site(table):
    rates = resolve_rates(table, "nextenergy", DAY)
    assert rates.missing == ("markup_export",)
    assert price_points(quarters(0.10), rates)[0].sell is None
    rates = resolve_rates(table, "nextenergy", DAY, {"markup_export": -0.0218})
    assert rates.markup_import == pytest.approx(0.021 / 1.21)


def test_easyenergy_from_own_site(table):
    rates = resolve_rates(table, "easyenergy", DAY)
    pts = price_points(quarters(0.10), rates)
    assert pts[0].buy == pytest.approx((0.10 + 0.02178 / 1.21 + EB) * 1.21, abs=SUM_TOLERANCE)
    assert pts[0].sell == pytest.approx(0.10, abs=SUM_TOLERANCE)


def test_frank_import_matches_own_widget(table):
    # Hour 1-12-2026 00:00 local from frankenergie.nl: market 0.17225, all-in 0.33742.
    rates = resolve_rates(table, "frank_energie", DAY, {"markup_export": 0.0})
    pts = price_points(quarters(0.17225, 0.17225, 0.17225, 0.17225), rates)
    assert pts[0].buy == pytest.approx(0.33742, abs=2e-5)


def test_tibber_from_own_site(table):
    rates = resolve_rates(table, "tibber", DAY)
    pts = price_points(quarters(0.20), rates)
    assert pts[0].buy == pytest.approx((0.20 + EB) * 1.21 + 0.018, abs=SUM_TOLERANCE)
    assert pts[0].sell == pytest.approx(0.20 - 0.018, abs=SUM_TOLERANCE)
    # within netting: buy minus the 0.018 verkoopvergoeding
    assert sell_in_saldo(pts[0], rates) == pytest.approx(pts[0].buy - 0.018, abs=SUM_TOLERANCE)


def test_missing_export_markup_with_bonus_on_markup(table):
    t = json.loads(json.dumps(table))
    period = t["suppliers"]["zonneplan"]["contracts"]["dynamic"]["periods"][0]
    period["markup_export"]["value"] = None
    rates = resolve_rates(t, "zonneplan", DAY)
    pts = price_points(quarters(0.10), rates, DAY_ALL)
    assert pts[0].buy is not None
    assert pts[0].sell is None
    # the bonus depends on the unknown markup, so the value within netting is unknown too
    assert sell_in_saldo(pts[0], rates) is None


def test_user_values_are_excl_vat_also_with_export_vat(table):
    day_2027 = date(2027, 1, 5)
    # The user says the supplier pays VAT on export (0.18.0).
    rates = resolve_rates(table, "energiedirect", day_2027, {"export_vat": True})
    assert rates.export_vat is True and rates.export_vat_known is True
    assert rates.markup_export == 0.0
    pts = price_points(quarters(0.10), rates, NIGHT_ALL)
    assert pts[0].sell == pytest.approx(0.10 * 1.21, abs=SUM_TOLERANCE)
    # a user markup is excl. VAT: VAT is added on top
    rates = resolve_rates(table, "energiedirect", day_2027, {"markup_export": 0.01, "export_vat": True})
    pts = price_points(quarters(0.10), rates, NIGHT_ALL)
    assert pts[0].sell == pytest.approx((0.10 + 0.01) * 1.21, abs=SUM_TOLERANCE)


def test_export_vat_known_and_user_override(table):
    day_2027 = date(2027, 1, 5)
    # Table says no VAT (Eneco); the user can override.
    e = resolve_rates(table, "eneco", day_2027, {"markup_export": -0.02})
    assert e.export_vat is False and e.export_vat_known is True
    e2 = resolve_rates(table, "eneco", day_2027, {"markup_export": -0.02, "export_vat": True})
    assert e2.export_vat is True
    # Table is silent (Tibber): no VAT assumed, but not known.
    tb = resolve_rates(table, "tibber", day_2027)
    assert tb.export_vat is False and tb.export_vat_known is False
    assert resolve_rates(table, "tibber", day_2027, {"export_vat": False}).export_vat_known is True
    # A markup the table gives incl. VAT is converted only when VAT is paid on export.
    z = resolve_rates(table, "delta_energie", day_2027, {"export_vat": True})
    assert z.export_vat is True


def test_vattenfall_and_powerpeers(table):
    v = resolve_rates(table, "vattenfall", DAY)
    assert v.resolution_minutes == 60
    pts = price_points(quarters(0.10, 0.10, 0.10, 0.10), v)
    assert pts[0].buy == pytest.approx((0.10 + EB) * 1.21 + 0.015, abs=SUM_TOLERANCE)
    assert pts[0].sell == pytest.approx(0.10, abs=SUM_TOLERANCE)
    p = resolve_rates(table, "powerpeers", DAY)
    assert p.resolution_minutes == 15
    assert p.missing == ()
    # 0.19.0: the export markup is an indication from comparison sites
    assert p.estimated == ("markup_export",)
    # 0.20.0: sites disagree (1,21 vs 1,00 ct), most recent site used, open for the user
    assert p.estimated_open == ("markup_export",)
    assert p.markup_export == pytest.approx(-0.0121)
    # widget 1-12-2026: all-in minus market (both incl. VAT) = 0,12085
    pts = price_points(quarters(0.20419 / 1.21), p)
    assert pts[0].buy - 0.20419 == pytest.approx(0.12085, abs=2e-5)


def test_essent_widget(table):
    r = resolve_rates(table, "essent", DAY)
    # tariefopbouw 1-12-2026 17:00: beursprijs 0,31034 incl. -> 0,44647; teruglevering 0,25648 - 0,02089
    pts = price_points(quarters(*[0.25648] * 4), r)
    assert pts[0].buy == pytest.approx(0.44647, abs=2e-5)
    assert pts[0].sell == pytest.approx(0.25648 - 0.02089, abs=SUM_TOLERANCE)


def test_eneco_and_oxxio_shown_hour_prices(table):
    for supplier in ("eneco", "oxxio"):
        r = resolve_rates(table, supplier, DAY)
        pts = price_points(quarters(*[0.25648] * 4), r)
        assert pts[0].buy == pytest.approx(0.44415, abs=2e-5)


def test_budget_zonnebonus_2027_with_cap(table):
    day = date(2027, 1, 5)
    r = resolve_rates(table, "budget_thuis", day, {"markup_import": 0.02})
    assert r.solar_bonus == pytest.approx(0.3)
    assert r.solar_bonus_max == pytest.approx(0.06)
    low = price_points(quarters(*[0.10] * 4), r, DAY_ALL)
    assert low[0].sell == pytest.approx(0.10 * 1.3, abs=SUM_TOLERANCE)
    high = price_points(quarters(*[0.30] * 4), r, DAY_ALL)
    assert high[0].sell == pytest.approx(0.30 + 0.06, abs=SUM_TOLERANCE)  # capped
    # Fixed monthly hours (0.14.0): the daylight callback no longer decides.
    inside = price_points(quarters(*[0.30] * 4), r, NIGHT_ALL)
    assert inside[0].sell == pytest.approx(0.36, abs=SUM_TOLERANCE)
    neg = price_points(quarters(*[-0.01] * 4), r, DAY_ALL)
    # 0.21.0: negative per quarter is allowed; the monthly mean is floored (export_month_correction)
    assert neg[0].sell == pytest.approx(-0.01, abs=SUM_TOLERANCE)
    assert r.export_min is None and r.export_month_floor == 0.0
    # 2026: no bonus yet
    r26 = resolve_rates(table, "budget_thuis", DAY, {"markup_import": 0.02})
    assert r26.solar_bonus == 0.0


@pytest.mark.parametrize(
    "supplier",
    ["greenchoice", "qurrent", "budget_thuis", "coolblue_energie", "engie"],
)
def test_unpublished_import_markup_needs_user_value(table, supplier):
    with pytest.raises(ValueMissing):
        resolve_rates(table, supplier, DAY)
    r = resolve_rates(table, supplier, DAY, {"markup_import": 0.02})
    assert price_points(quarters(0.10), r, DAY_ALL)[0].buy == pytest.approx((0.10 + 0.02 + EB) * 1.21, abs=SUM_TOLERANCE)


def test_energyzero_family(table):
    s = resolve_rates(table, "samsam", DAY)
    assert s.markup_import == pytest.approx(0.021118 / 1.21)
    assert s.resolution_minutes == 60
    h = resolve_rates(table, "hegg_energy", DAY)
    assert h.markup_import == pytest.approx(0.022)
    assert h.missing == () and h.markup_export == pytest.approx(-0.02242)
    su = resolve_rates(table, "sunergy", DAY)
    assert su.markup_import == pytest.approx(0.02242) and su.markup_export == pytest.approx(-0.02242)
    for supplier in ("solaredge_energie", "groenestroomlokaal"):
        with pytest.raises(ValueMissing):
            resolve_rates(table, supplier, DAY)


def test_smaller_suppliers(table):
    e = resolve_rates(table, "energiek", DAY)
    assert e.markup_import == pytest.approx(0.0149)
    assert e.resolution_minutes == 15
    pts = price_points(quarters(0.10), e, DAY_ALL)
    assert pts[0].buy == pytest.approx((0.10 + 0.0149 + EB) * 1.21, abs=SUM_TOLERANCE)
    assert pts[0].sell == pytest.approx(0.10 - 0.0149, abs=SUM_TOLERANCE)
    n = resolve_rates(table, "noord_energie", DAY)
    assert n.markup_import == pytest.approx(0.016)
    # 0.19.0: export markup is an indication (most recent comparison site)
    assert n.missing == () and n.estimated == ("markup_export",)
    assert n.markup_export == pytest.approx(-0.01815)
    s = resolve_rates(table, "samenom", DAY)
    assert s.markup_import == pytest.approx(0.025 / 1.21)
    pts = price_points(quarters(0.10), s, DAY_ALL)
    # tarievenblad: levering = EB 0,11085 incl. + 0,025 incl.
    assert pts[0].buy == pytest.approx(0.10 * 1.21 + 0.13585, abs=2e-5)
    assert pts[0].sell == pytest.approx(0.10 - 0.025, abs=SUM_TOLERANCE)
    assert resolve_rates(table, "energie_vanons", DAY, {"markup_import": 0.02}).resolution_minutes == 60
    for supplier in ("innova_energie", "energie_vanons", "mega", "groenpand"):
        with pytest.raises(ValueMissing):
            resolve_rates(table, supplier, DAY)


def test_frank_quarter_variant_keeps_quarter_prices(table):
    # Same markup as frank_energie, but quarter prices instead of the hourly mean.
    q = quarters(0.10, 0.20, 0.30, 0.40)
    hour = price_points(q, resolve_rates(table, "frank_energie", DAY, {"markup_export": 0.0}))
    quarter = price_points(q, resolve_rates(table, "frank_energie_kwartier", DAY, {"markup_export": 0.0}))
    assert len({round(p.buy, 9) for p in hour[:4]}) == 1
    assert quarter[0].buy < quarter[3].buy
    assert sum(p.buy for p in quarter[:4]) / 4 == pytest.approx(hour[0].buy, abs=SUM_TOLERANCE)


def test_export_2027_round(table):
    """Teruglevering vanaf 2027 uit eigen bronnen (ronde 18-12-2026)."""
    jan = date(2027, 1, 15)
    assert resolve_rates(table, "energiedirect", jan).markup_export == 0.0
    assert "markup_export" in resolve_rates(table, "energiedirect", date(2026, 12, 15)).missing
    assert resolve_rates(table, "nextenergy", jan).markup_export == 0.0
    assert resolve_rates(table, "engie", jan, {"markup_import": 0.019}).markup_export == pytest.approx(-0.019)
    assert resolve_rates(table, "frank_energie", jan).markup_export == pytest.approx(0.0182)
    assert resolve_rates(table, "qurrent", jan, {"markup_import": 0.02}).markup_export == 0.0
    assert resolve_rates(table, "innova_energie", jan, {"markup_import": 0.02}).markup_export == 0.0
