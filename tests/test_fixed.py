"""Fixed and variable contracts as a catch-all (V18)."""

from datetime import date, datetime, timedelta, timezone

import pytest

from conftest import DATA
from energieprijzen_core.contract import SUM_TOLERANCE, MarketPrice
from energieprijzen_core.fixed import (
    FixedContract,
    fixed_price_points,
    fixed_rates,
    fixed_sell_in_saldo,
    nl_offpeak,
)
from energieprijzen_core.tariff_table import load_table
from energieprijzen_core.vectors import build_vectors, check_vectors

UTC = timezone.utc
EB26, EB27, VAT = 0.09161, 0.08802, 0.21
DAY = date(2026, 12, 1)  # Tuesday
NOON = datetime(2026, 12, 1, 11, 0, tzinfo=UTC)  # 12:00 local
NIGHT = datetime(2026, 12, 1, 23, 0, tzinfo=UTC)  # 00:00 local Wednesday


@pytest.fixture(scope="module")
def table():
    return load_table(DATA)


def grid(start, n=1, minutes=15):
    return [MarketPrice(start + timedelta(minutes=minutes * i), start + timedelta(minutes=minutes * (i + 1)), 9.99)
            for i in range(n)]


def test_single_rate_with_feed_in_and_costs(table):
    c = FixedContract(supply=0.10, feed_in=0.05, feed_in_cost=0.02)
    r = fixed_rates(table, DAY, c)
    assert r.missing == ()
    p = fixed_price_points(grid(NOON), r)[0]
    assert p.market == 0.0  # market price is ignored
    assert p.buy == pytest.approx((0.10 + EB26) * (1 + VAT), abs=SUM_TOLERANCE)
    assert p.sell == pytest.approx(0.05 - 0.02 * (1 + VAT), abs=SUM_TOLERANCE)
    assert fixed_sell_in_saldo(p, r) == pytest.approx(p.buy - 0.02 * (1 + VAT), abs=SUM_TOLERANCE)
    bp, sp = p.buy_parts, p.sell_parts
    assert p.buy == pytest.approx(p.market + bp.markup + bp.energy_tax + bp.network + bp.levies + bp.vat)
    assert p.sell == pytest.approx(p.market + sp.markup + sp.energy_tax + sp.vat + sp.bonus)


def test_offpeak_rate(table):
    c = FixedContract(supply=0.10, supply_offpeak=0.08)
    r = fixed_rates(table, DAY, c)
    with pytest.raises(ValueError):
        fixed_price_points(grid(NOON), r)
    day, night = fixed_price_points(grid(NOON) + grid(NIGHT), r, nl_offpeak)
    assert day.buy == pytest.approx((0.10 + EB26) * (1 + VAT), abs=SUM_TOLERANCE)
    assert night.buy == pytest.approx((0.08 + EB26) * (1 + VAT), abs=SUM_TOLERANCE)


def test_nl_offpeak_rule():
    assert not nl_offpeak(NOON)  # Tuesday 12:00
    assert nl_offpeak(NIGHT)  # Wednesday 00:00
    assert nl_offpeak(datetime(2026, 12, 1, 22, 0, tzinfo=UTC))  # 23:00 local
    assert not nl_offpeak(datetime(2026, 12, 1, 6, 0, tzinfo=UTC))  # 07:00 local
    assert nl_offpeak(datetime(2026, 12, 5, 11, 0, tzinfo=UTC))  # Saturday


def test_missing_feed_in_only_blocks_sell(table):
    r = fixed_rates(table, DAY, FixedContract(supply=0.10))
    assert r.missing == ("feed_in",)
    p = fixed_price_points(grid(NOON), r)[0]
    assert p.sell is None
    assert p.buy > 0
    assert fixed_sell_in_saldo(p, r) == pytest.approx(p.buy, abs=SUM_TOLERANCE)


def test_2027_no_netting_new_tax(table):
    r = fixed_rates(table, date(2027, 1, 5), FixedContract(supply=0.10, feed_in=0.05))
    p = fixed_price_points(grid(datetime(2027, 1, 5, 11, 0, tzinfo=UTC)), r)[0]
    assert p.buy == pytest.approx((0.10 + EB27) * (1 + VAT), abs=SUM_TOLERANCE)
    assert p.sell == pytest.approx(0.05, abs=SUM_TOLERANCE)
    assert fixed_sell_in_saldo(p, r) is None


def test_hour_grid_gives_quarters(table):
    r = fixed_rates(table, DAY, FixedContract(supply=0.10))
    assert len(fixed_price_points(grid(NOON, 1, 60), r)) == 4


def test_from_dict_and_meta(table):
    c = FixedContract.from_dict({"supply": 0.1, "feed_in": None, "supply_offpeak": None})
    assert c == FixedContract(supply=0.1)
    assert len(fixed_rates(table, DAY, c).meta) == 2  # only VAT and energy tax


def test_fixed_vectors(table):
    doc = build_vectors(table)
    assert len(doc["fixed_vectors"]) == 2
    assert check_vectors(doc, table) == []
    exp = doc["fixed_vectors"][0]["expected"]
    assert {e["offpeak"] for e in exp} == {True, False}
    changed = load_table(DATA)
    changed["countries"]["NL"]["energy_tax"][0]["tariff"]["value"] = 0.2
    assert any(e.startswith("fixed") for e in check_vectors(doc, changed))
