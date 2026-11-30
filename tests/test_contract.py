"""Fixed test cases from the opdracht (par. 9) for the sensor contract."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from energieprijzen_core.contract import (
    SCHEMA_VERSION,
    SUM_TOLERANCE,
    UNRECORDED_ATTRIBUTES,
    BuyParts,
    PricePoint,
    SellParts,
    TariffValueMeta,
    build_buy_attributes,
    build_sell_attributes,
    compose_buy,
    compose_sell,
    expand_to_quarters,
    nl_buy_parts,
    quarters_in_day,
    tariff_checked,
    tariff_verified,
    to_excl_vat,
)

AMS = ZoneInfo("Europe/Amsterdam")
T0 = datetime(2026, 11, 30, 12, 0, tzinfo=AMS)


def q(start: datetime, market: float, buy: BuyParts, sell: SellParts) -> PricePoint:
    return PricePoint(start, start + timedelta(minutes=15), market, buy, sell)


# --- Som van de onderdelen -------------------------------------------------


@pytest.mark.parametrize("market", [-0.25, -0.01, 0.0, 0.05, 0.4])
def test_buy_is_sum_of_parts(market):
    parts = BuyParts(markup=0.02, energy_tax=0.09, network=0.01, levies=0.003, vat=0.03, bonus=0.004)
    p = q(T0, market, parts, SellParts())
    expected = market + 0.02 + 0.09 + 0.01 + 0.003 + 0.03 - 0.004
    assert p.buy == pytest.approx(expected, abs=SUM_TOLERANCE)
    assert p.as_dict()["buy"] == pytest.approx(compose_buy(market, parts))


@pytest.mark.parametrize("market", [-0.25, 0.0, 0.07])
def test_sell_is_sum_of_parts(market):
    parts = SellParts(markup=-0.0218, energy_tax=0.09, vat=0.02, bonus=0.007)
    p = q(T0, market, BuyParts(), parts)
    expected = market - 0.0218 + 0.09 + 0.02 + 0.007
    assert p.sell == pytest.approx(expected, abs=SUM_TOLERANCE)
    assert p.as_dict()["sell"] == pytest.approx(compose_sell(market, parts))


# --- Teken van sell --------------------------------------------------------


def test_sell_positive_means_received():
    p = q(T0, 0.08, BuyParts(), SellParts(markup=0.02))
    assert p.sell > 0


def test_sell_negative_when_customer_pays():
    # Negatieve marktprijs zonder bonus: de klant betaalt voor teruglevering.
    p = q(T0, -0.05, BuyParts(), SellParts(markup=-0.02))
    assert p.sell < 0


def test_export_costs_lower_sell():
    with_costs = q(T0, 0.08, BuyParts(), SellParts(markup=-0.02))
    without = q(T0, 0.08, BuyParts(), SellParts())
    assert with_costs.sell < without.sell


# --- NL-formule en negatieve marktprijs ------------------------------------


def test_nl_formula():
    parts = nl_buy_parts(market=0.10, markup=0.02, energy_tax=0.09, vat_rate=0.21)
    p = q(T0, 0.10, parts, SellParts())
    assert p.buy == pytest.approx((0.10 + 0.02 + 0.09) * 1.21)


def test_nl_negative_market_energy_tax_still_due_buy_positive():
    parts = nl_buy_parts(market=-0.05, markup=0.02, energy_tax=0.09, vat_rate=0.21)
    p = q(T0, -0.05, parts, SellParts())
    assert parts.energy_tax == 0.09
    assert p.buy == pytest.approx((-0.05 + 0.02 + 0.09) * 1.21)
    assert p.buy > 0


def test_nl_very_negative_market_buy_negative():
    parts = nl_buy_parts(market=-0.40, markup=0.02, energy_tax=0.09, vat_rate=0.21)
    p = q(T0, -0.40, parts, SellParts())
    assert p.buy < 0


# --- source_incl_vat -------------------------------------------------------


def test_source_incl_vat_true_and_false_give_same_buy():
    vat = 0.21
    markup_from_incl = to_excl_vat(0.0242, source_incl_vat=True, vat_rate=vat)
    markup_from_excl = to_excl_vat(0.0242 / 1.21, source_incl_vat=False, vat_rate=vat)
    a = nl_buy_parts(market=0.1, markup=markup_from_incl, energy_tax=0.09, vat_rate=vat)
    b = nl_buy_parts(market=0.1, markup=markup_from_excl, energy_tax=0.09, vat_rate=vat)
    assert compose_buy(0.1, a) == pytest.approx(compose_buy(0.1, b), abs=SUM_TOLERANCE)


# --- tariff_checked / tariff_verified --------------------------------------


def test_tariff_checked_is_oldest():
    vals = [
        TariffValueMeta(date(2026, 11, 25), True),
        TariffValueMeta(date(2026, 3, 1), True),
        TariffValueMeta(date(2026, 10, 1), True),
    ]
    assert tariff_checked(vals) == date(2026, 3, 1)


def test_tariff_verified_only_if_all():
    assert tariff_verified([TariffValueMeta(date(2026, 1, 1), True)] * 3)
    assert not tariff_verified(
        [TariffValueMeta(date(2026, 1, 1), True), TariffValueMeta(date(2026, 1, 1), False)]
    )
    assert not tariff_verified([])


# --- Zomertijd en kwartieren -----------------------------------------------


@pytest.mark.parametrize(
    ("day", "expected"),
    [(date(2026, 3, 29), 92), (date(2026, 10, 25), 100), (date(2026, 11, 30), 96)],
)
def test_quarters_in_day_dst(day, expected):
    assert quarters_in_day(day, AMS) == expected


def test_hourly_price_becomes_four_equal_quarters():
    hour = PricePoint(T0, T0 + timedelta(hours=1), 0.12, BuyParts(markup=0.02), SellParts())
    quarters = expand_to_quarters([hour])
    assert len(quarters) == 4
    assert [p.start for p in quarters] == [T0 + timedelta(minutes=15 * i) for i in range(4)]
    assert {p.market for p in quarters} == {0.12}
    assert {p.buy for p in quarters} == {hour.buy}


def test_quarters_pass_through():
    p = q(T0, 0.1, BuyParts(), SellParts())
    assert expand_to_quarters([p]) == [p]


def test_odd_interval_rejected():
    p = PricePoint(T0, T0 + timedelta(minutes=20), 0.1)
    with pytest.raises(ValueError):
        expand_to_quarters([p])


def test_naive_datetime_rejected():
    with pytest.raises(ValueError):
        PricePoint(datetime(2026, 1, 1), datetime(2026, 1, 1, 0, 15), 0.1)


# --- Attributen (schema 1) -------------------------------------------------


def _day():
    return [
        q(T0 + timedelta(minutes=15 * i), 0.1 + i / 100, BuyParts(markup=0.02), SellParts(markup=-0.01))
        for i in range(4)
    ]


def test_buy_attributes_schema_1():
    today = _day()
    attrs = build_buy_attributes(
        supplier="voorbeeld",
        country="NL",
        today=today,
        tomorrow=[],
        market_source="entsoe",
        tariff_values=[TariffValueMeta(date(2026, 11, 1), True)],
    )
    assert attrs["schema"] == SCHEMA_VERSION == 1
    assert attrs["currency"] == "EUR"
    assert attrs["resolution_minutes"] == 15
    assert attrs["capacity_tariff"] is None and attrs["check"] is None
    assert attrs["tariff_checked"] == "2026-11-01"
    assert [r["value"] for r in attrs["raw_today"]] == [p.buy for p in today]
    assert attrs["prices"][0].keys() >= {"start", "end", "market", "buy", "sell", "buy_parts", "sell_parts"}
    assert set(attrs["prices"][0]["buy_parts"]) == {"markup", "energy_tax", "network", "levies", "vat", "bonus"}
    assert set(attrs["prices"][0]["sell_parts"]) == {"markup", "energy_tax", "vat", "bonus"}


def test_sell_attributes_carry_sell_values():
    today = _day()
    attrs = build_sell_attributes(
        supplier="voorbeeld",
        today=today,
        tomorrow=[],
        tariff_values=[TariffValueMeta(date(2026, 11, 1), False)],
    )
    assert set(attrs) == {"schema", "supplier", "tariff_checked", "tariff_verified", "raw_today", "raw_tomorrow"}
    assert [r["value"] for r in attrs["raw_today"]] == [p.sell for p in today]
    assert attrs["tariff_verified"] is False


def test_large_attributes_unrecorded():
    assert UNRECORDED_ATTRIBUTES == {"prices", "raw_today", "raw_tomorrow", "check"}
