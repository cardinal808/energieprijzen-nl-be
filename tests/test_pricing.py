"""NL all-in prices per supplier: one known test day per supplier in the core.

Market prices are made up; expected values follow the documented rules.
"""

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
    pts = price_points(quarters(0.10, -0.05), rates)
    markup = 0.02 / 1.21
    assert pts[0].buy == pytest.approx((0.10 + markup + EB) * 1.21, abs=SUM_TOLERANCE)
    # sell: market + 0.02 + 10% of (market + 0.02) when market > 0
    assert pts[0].sell == pytest.approx(0.10 + 0.02 + 0.1 * 0.12, abs=SUM_TOLERANCE)
    # negative market: no bonus, buy still includes energy tax
    assert pts[1].sell == pytest.approx(-0.05 + 0.02, abs=SUM_TOLERANCE)
    assert pts[1].buy == pytest.approx((-0.05 + markup + EB) * 1.21, abs=SUM_TOLERANCE)
    assert rates.saldering is True
    assert sell_in_saldo(pts[0], rates) == pts[0].buy


def test_zonneplan_2027_export_vat(table):
    rates = resolve_rates(table, "zonneplan", date(2027, 1, 5))
    pts = price_points(quarters(0.10), rates)
    assert rates.saldering is False
    assert rates.energy_tax == pytest.approx(0.088)
    assert pts[0].sell == pytest.approx(0.10 * 1.21 + 0.02 + 0.1 * 0.12, abs=SUM_TOLERANCE)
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


@pytest.mark.parametrize(
    "supplier",
    ["nextenergy", "easyenergy", "energiedirect", "tibber", "frank_energie"],
)
def test_null_suppliers_need_user_values(table, supplier):
    with pytest.raises(ValueMissing):
        resolve_rates(table, supplier, DAY)
    rates = resolve_rates(table, supplier, DAY, {"markup_import": 0.0242, "markup_export": -0.0218})
    pts = price_points(quarters(0.10, 0.10, 0.10, 0.10), rates)
    assert pts[0].buy == pytest.approx((0.10 + 0.0242 / 1.21 + EB) * 1.21, abs=SUM_TOLERANCE)
    assert pts[0].sell == pytest.approx(0.10 - 0.0218, abs=SUM_TOLERANCE)
    # user values are not table values: only VAT and energy tax count as tariff meta
    assert len(rates.meta) == 2


def test_user_value_overrides_table(table):
    rates = resolve_rates(table, "zonneplan", DAY, {"markup_import": 0.0121})
    assert rates.markup_import == pytest.approx(0.01)


def test_custom_supplier(table):
    rates = resolve_rates(table, "custom", DAY, {"markup_import": 0.0242, "markup_export": 0.0})
    assert rates.resolution_minutes == 15
    with pytest.raises(ValueMissing):
        resolve_rates(table, "custom", DAY, {"markup_import": 0.02})


def test_parts_add_up(table):
    rates = resolve_rates(table, "zonneplan", DAY)
    for p in price_points(quarters(0.3, 0.0, -0.4), rates):
        bp, sp = p.buy_parts, p.sell_parts
        assert p.buy == pytest.approx(
            p.market + bp.markup + bp.energy_tax + bp.network + bp.levies + bp.vat - bp.bonus
        )
        assert p.sell == pytest.approx(p.market + sp.markup + sp.energy_tax + sp.vat + sp.bonus)


def test_to_hourly_keeps_hours():
    hour = [MarketPrice(T0, T0 + timedelta(hours=1), 0.2)]
    assert to_hourly(hour) == hour
