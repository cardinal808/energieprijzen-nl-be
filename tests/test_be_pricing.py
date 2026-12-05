"""BE pricing rules (P5b-1): Flanders, digital meter, residential."""

from datetime import date, datetime, timedelta, timezone

import pytest

from conftest import DATA
from energieprijzen_core.be import MARKET_ZONE, BeRates, average_month_peak, capacity_tariff
from energieprijzen_core.contract import SUM_TOLERANCE, MarketPrice
from energieprijzen_core.pricing import price_points, resolve_rates, sell_in_saldo
from energieprijzen_core.tariff_table import ValueMissing, load_table

UTC = timezone.utc
DEC = date(2026, 12, 15)
JAN = date(2027, 1, 15)
NOON = datetime(2026, 12, 15, 11, 0, tzinfo=UTC)
USER = {"factor": 1.0, "markup_import": 0.02, "markup_export": -0.02}
# Fluvius West, tariff lists 2026 and 2027 (kWh + ODV + surcharges), excl. VAT
WEST_2026 = 0.0280823 + 0.0332887 + 0.0018227
WEST_2027 = 0.0310589 + 0.0353851 + 0.0016253


@pytest.fixture(scope="module")
def table():
    return load_table(DATA)


def hour(price, start=NOON):
    return [MarketPrice(start, start + timedelta(hours=1), price)]


def test_eneco_be_formula(table):
    r = resolve_rates(table, "eneco_be", DEC, country="BE", grid_area="fluvius_west")
    assert isinstance(r, BeRates)
    assert (r.vat_rate, r.factor, r.factor_export) == (0.06, 1.02, 1.0)
    assert r.network == pytest.approx(WEST_2026)
    assert r.levies == pytest.approx(0.0422)
    assert r.fixed_per_day == pytest.approx(100 / 365 / 1.06, rel=1e-5)  # 100 EUR/year incl. 6% VAT
    assert r.saldering is False and r.missing == ()
    pts = price_points(hour(0.10), r)
    assert len(pts) == 4
    p = pts[0]
    assert p.buy == pytest.approx((1.02 * 0.10 + 0.01027 + WEST_2026 + 0.0422) * 1.06, abs=SUM_TOLERANCE)
    assert p.sell == pytest.approx(0.10 - 0.013, abs=SUM_TOLERANCE)
    assert sell_in_saldo(p, r) is None
    bp, sp = p.buy_parts, p.sell_parts
    assert p.buy == pytest.approx(p.market + bp.markup + bp.energy_tax + bp.network + bp.levies + bp.vat)
    assert p.sell == pytest.approx(p.market + sp.markup + sp.energy_tax + sp.vat + sp.bonus)


def test_negative_belpex(table):
    r = resolve_rates(table, "eneco_be", DEC, country="BE", grid_area="fluvius_west")
    p = price_points(hour(-0.05), r)[0]
    assert p.buy == pytest.approx((1.02 * -0.05 + 0.01027 + WEST_2026 + 0.0422) * 1.06, abs=SUM_TOLERANCE)
    assert p.sell == pytest.approx(-0.05 - 0.013, abs=SUM_TOLERANCE)  # injecting costs money


def test_2027_network_and_levies(table):
    r = resolve_rates(table, "engie_be", JAN, USER, country="BE", grid_area="fluvius_west")
    assert r.network == pytest.approx(WEST_2027)
    assert r.levies == pytest.approx(0.0392)
    assert r.data_management_per_year == pytest.approx(18.48)
    assert r.capacity_eur_per_kw_year == pytest.approx(62.4539829)


def test_levies_periods(table):
    lev = lambda d: resolve_rates(table, "engie_be", d, USER, country="BE", grid_area="fluvius_west").levies  # noqa: E731
    assert lev(date(2026, 3, 1)) == pytest.approx(0.04941)
    assert lev(date(2026, 9, 1)) == pytest.approx(0.046)
    assert lev(date(2026, 11, 1)) == pytest.approx(0.0422)
    assert lev(date(2028, 2, 1)) == pytest.approx(0.0362)


def test_missing_values(table):
    with pytest.raises(ValueMissing) as e:
        resolve_rates(table, "engie_be", DEC, country="BE", grid_area="fluvius_west")
    assert e.value.field == "factor"
    with pytest.raises(ValueMissing) as e:
        resolve_rates(table, "eneco_be", DEC, country="BE")
    assert e.value.field == "grid_area"
    with pytest.raises(ValueMissing) as e:
        resolve_rates(table, "eneco_be", DEC, country="BE", grid_area="ores_namur")
    assert e.value.field == "grid_area"
    r = resolve_rates(table, "engie_be", DEC, {"factor": 1.0, "markup_import": 0.02}, country="BE", grid_area="fluvius_west")
    assert set(r.missing) == {"markup_export", "fixed_per_day"}
    p = price_points(hour(0.1), r)[0]
    assert p.sell is None and p.buy > 0
    assert r.factor_export == 1.0  # defaults to factor


def test_every_flemish_area_has_network_tariffs(table):
    areas = table["countries"]["BE"]["regions"]["VL"]["grid_areas"]
    for key in areas:
        for d in (DEC, JAN):
            r = resolve_rates(table, "eneco_be", d, country="BE", grid_area=key)
            assert 0.04 < r.network < 0.08, key
            rate, min_kw, _ = capacity_tariff(table, key, d)
            assert min_kw == 2.5 and 45 < rate < 70


def test_average_month_peak():
    assert average_month_peak([]) == 2.5
    assert average_month_peak([2.0, 4.0]) == pytest.approx(3.25)  # 2.0 counts as 2.5
    assert average_month_peak([1.0] * 3 + [5.0] * 12) == pytest.approx(5.0)  # last 12 only
    # VNR example: a month of 2 kW counts as 2.5; 48.5 / 12 (VNR rounds to 4 kW)
    assert average_month_peak([4, 5, 4, 3, 3, 4, 2, 4, 3, 6, 5, 5]) == pytest.approx(48.5 / 12)


def test_market_zone():
    assert MARKET_ZONE["BE"] == "10YBE----------2"
