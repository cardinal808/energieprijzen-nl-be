"""Variabele Belgische contracten (kern 0.17.0): Ecopower Groene Burgerstroom."""

from datetime import date, datetime, timedelta, timezone

import pytest

from conftest import DATA
from energieprijzen_core.be import index_value
from energieprijzen_core.contract import SUM_TOLERANCE, MarketPrice
from energieprijzen_core.pricing import price_points, resolve_rates
from energieprijzen_core.tariff_table import ValueMissing, load_table

GBS = "ecopower_groene_burgerstroom"
AREA = "fluvius_west"


@pytest.fixture(scope="module")
def table():
    return load_table(DATA)


def rates(table, on):
    return resolve_rates(table, GBS, on, country="BE", grid_area=AREA, contract="variable")


def day(on, prices):
    start = datetime(on.year, on.month, on.day, tzinfo=timezone.utc)
    return [MarketPrice(start + timedelta(hours=i), start + timedelta(hours=i + 1), p) for i, p in enumerate(prices)]


def test_november_card(table):
    """Kaart november 2026: afname 0,2039 en injectie 0,1084 euro/kWh (werkelijke RLP en SPP)."""
    r = rates(table, date(2026, 11, 15))
    assert r.contract == "variable" and r.index_estimate is False
    assert r.markup_import == pytest.approx(0.2039, abs=5e-5)
    assert r.markup_export == pytest.approx(0.1084, abs=5e-5)
    assert r.certificates == pytest.approx(0.01492)
    assert r.factor == 0.0 and r.factor_export == 0.0


def test_2027_estimate_card(table):
    """Inschatting-kaart, formules vanaf 1-1-2027: 18,32 c€ incl. GSC/WKK, injectie 4,55 c€."""
    r = rates(table, date(2027, 1, 15))
    assert r.index_estimate is True
    assert r.markup_import == pytest.approx(0.168281, abs=1e-6)
    assert r.markup_import + r.certificates == pytest.approx(0.1832, abs=5e-5)
    assert r.markup_export == pytest.approx(0.0455, abs=5e-5)


def test_december_uses_estimate_with_old_formula(table):
    r = rates(table, date(2026, 12, 15))
    assert r.index_estimate is True
    assert r.markup_import == pytest.approx(0.5 * 0.162402 + 0.085)
    assert dict((n, (v, e)) for n, v, e in r.index_values) == {
        "epex_rlp_month": (0.162402, True),
        "epex_spp_month": (0.135134, True),
    }


def test_same_price_every_quarter_and_market_zero(table):
    r = rates(table, date(2027, 1, 15))
    pts = price_points(day(date(2027, 1, 15), [0.05, 0.40, -0.10]), r)
    assert len(pts) == 12
    assert len({round(p.buy, 9) for p in pts}) == 1
    assert len({round(p.sell, 9) for p in pts}) == 1
    p = pts[0]
    assert p.market == 0.0
    excl = r.markup_import + r.certificates + r.network + r.levies
    assert p.buy == pytest.approx(excl * 1.06, abs=SUM_TOLERANCE)
    assert p.sell == pytest.approx(r.markup_export, abs=SUM_TOLERANCE)


def test_injection_never_negative(table):
    t = dict(table)
    t["countries"] = dict(table["countries"])
    be = dict(table["countries"]["BE"])
    idx = dict(be["indices"])
    neg = {"from": "2027-02-01", "value": dict(idx["epex_spp_month"][-1]["value"], value=-0.5)}
    idx["epex_spp_month"] = idx["epex_spp_month"] + [neg]
    be["indices"] = idx
    t["countries"]["BE"] = be
    r = resolve_rates(t, GBS, date(2027, 2, 10), country="BE", grid_area=AREA, contract="variable")
    assert r.markup_export == 0.0
    assert ("epex_spp_month", -0.5, False) in r.index_values  # werkelijke waarde van februari


def test_actual_month_wins_over_estimate(table):
    v, est, _ = index_value(table, "epex_rlp_month", date(2026, 11, 30))
    assert v == 0.23779468 and est is False
    v, est, _ = index_value(table, "epex_rlp_month", date(2027, 3, 1))
    assert v == 0.162402 and est is True
    with pytest.raises(ValueMissing):
        index_value(table, "epex_rlp_month", date(2026, 10, 1))


def test_contract_errors(table):
    with pytest.raises(ValueMissing):
        resolve_rates(table, GBS, date(2027, 1, 15), country="BE", grid_area=AREA)  # geen dynamisch contract
    with pytest.raises(ValueMissing):
        resolve_rates(table, "ecopower", date(2027, 1, 15), country="BE", grid_area=AREA, contract="variable")
    with pytest.raises(ValueError):
        resolve_rates(table, "tibber", date(2027, 1, 15), contract="variable")


def test_dynamic_ecopower_newer_card(table):
    r = resolve_rates(table, "ecopower", date(2026, 12, 15), country="BE", grid_area=AREA)
    assert r.factor == pytest.approx(1.02) and r.fixed_per_day == pytest.approx(60 / 365 / 1.0, rel=1e-3)
