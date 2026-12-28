"""Own contract in Belgium: fixed energy price for consumption, injection on Belpex.

Route 1 for users with a contract that is not in the table (e.g. a fixed
consumption price with a variable injection price). Everything the supplier
decides comes from the user; network, levies and capacity stay per grid area
from the table. No core change needed: works from core 0.13.0 (certificates_kwh).
"""

from datetime import date, datetime, timedelta, timezone

import pytest

from conftest import DATA
from energieprijzen_core.contract import SUM_TOLERANCE, MarketPrice
from energieprijzen_core.pricing import price_points, resolve_rates
from energieprijzen_core.tariff_table import load_table

DAY = date(2027, 1, 15)
START = datetime(2027, 1, 15, 11, 0, tzinfo=timezone.utc)
AREA = "fluvius_west"

# Example contract (excl. 6% VAT): energy 0.12 EUR/kWh fixed, bijdrage groene
# stroom en WKK 0.015, fixed fee 60 EUR/year; injection 0.98 x Belpex - 0.015.
OWN = {
    "factor": 0.0,
    "markup_import": 0.12,
    "certificates_kwh": 0.015,
    "fixed_per_day": 60 / 365,
    "factor_export": 0.98,
    "markup_export": -0.015,
}


@pytest.fixture(scope="module")
def table():
    return load_table(DATA)


def hour(price):
    return [MarketPrice(START, START + timedelta(hours=1), price)]


@pytest.fixture(scope="module", params=["eneco_be", "engie_be", "totalenergies", "bolt"])
def rates(request, table):
    """Any BE supplier works as a carrier: the user amounts replace all of its own."""
    return resolve_rates(table, request.param, DAY, OWN, country="BE", grid_area=AREA)


def test_no_supplier_values_used(rates):
    # export_min is not a user value: a carrier with a floor would leak it into the own contract
    assert rates.export_min is None
    assert rates.missing == ()
    assert rates.estimated == ()
    assert rates.factor == 0.0
    assert rates.markup_import == pytest.approx(0.12)
    assert rates.certificates == pytest.approx(0.015)
    assert rates.fixed_per_day == pytest.approx(60 / 365)


@pytest.mark.parametrize("belpex", [-0.05, 0.0, 0.08, 0.30])
def test_buy_is_fixed(rates, belpex):
    buy = price_points(hour(belpex), rates)[0].buy
    expected = (0.12 + 0.015 + rates.network + rates.levies) * 1.06
    assert buy == pytest.approx(expected, abs=SUM_TOLERANCE)


@pytest.mark.parametrize("belpex", [-0.05, 0.0, 0.08, 0.30])
def test_sell_follows_belpex(rates, belpex):
    sell = price_points(hour(belpex), rates)[0].sell
    assert sell == pytest.approx(0.98 * belpex - 0.015, abs=SUM_TOLERANCE)


def test_sell_can_exceed_buy(rates):
    """At a high Belpex the injection price can be above the fixed consumption price."""
    pts = price_points(hour(0.60), rates)
    assert pts[0].sell > pts[0].buy


def test_network_follows_grid_area(table):
    west = resolve_rates(table, "eneco_be", DAY, OWN, country="BE", grid_area="fluvius_west")
    other = resolve_rates(table, "eneco_be", DAY, OWN, country="BE", grid_area="fluvius_antwerpen")
    assert west.markup_import == other.markup_import
    assert (west.network, west.capacity_eur_per_kw_year) != (other.network, other.capacity_eur_per_kw_year)


def test_sum_rules(rates):
    p = price_points(hour(0.08), rates)[0]
    assert p.buy == pytest.approx(p.market + sum(p.buy_parts.__dict__.values()), abs=SUM_TOLERANCE)
    assert p.sell == pytest.approx(p.market + sum(p.sell_parts.__dict__.values()), abs=SUM_TOLERANCE)
