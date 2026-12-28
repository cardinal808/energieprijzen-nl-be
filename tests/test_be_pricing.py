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
ENECO_CERT = 0.0151 / 1.06  # bijdrage groene stroom en WKK, card incl. 6% VAT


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
    assert p.buy == pytest.approx((1.02 * 0.10 + 0.01027 + ENECO_CERT + WEST_2026 + 0.0422) * 1.06, abs=SUM_TOLERANCE)
    assert p.sell == pytest.approx(0.10 - 0.013, abs=SUM_TOLERANCE)
    assert sell_in_saldo(p, r) is None
    bp, sp = p.buy_parts, p.sell_parts
    assert p.buy == pytest.approx(p.market + bp.markup + bp.energy_tax + bp.network + bp.levies + bp.vat)
    assert p.sell == pytest.approx(p.market + sp.markup + sp.energy_tax + sp.vat + sp.bonus)


def test_negative_belpex(table):
    r = resolve_rates(table, "eneco_be", DEC, country="BE", grid_area="fluvius_west")
    p = price_points(hour(-0.05), r)[0]
    assert p.buy == pytest.approx((1.02 * -0.05 + 0.01027 + ENECO_CERT + WEST_2026 + 0.0422) * 1.06, abs=SUM_TOLERANCE)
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
        resolve_rates(table, "servolt_energie", DEC, country="BE", grid_area="fluvius_west")
    assert e.value.field == "markup_import"
    with pytest.raises(ValueMissing) as e:
        resolve_rates(table, "eneco_be", DEC, country="BE")
    assert e.value.field == "grid_area"
    with pytest.raises(ValueMissing) as e:
        resolve_rates(table, "eneco_be", DEC, country="BE", grid_area="ores_namur")
    assert e.value.field == "grid_area"
    r = resolve_rates(table, "servolt_energie", DEC, {"factor": 1.0, "markup_import": 0.02}, country="BE", grid_area="fluvius_west")
    assert set(r.missing) == {"markup_export", "fixed_per_day", "certificates_kwh"}
    assert r.certificates == 0.0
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


def test_energie_be_december_card(table):
    r = resolve_rates(table, "energie_be", DEC, country="BE", grid_area="fluvius_imewo")
    assert (r.factor, r.factor_export, r.resolution_minutes) == (1.02, 1.01, 15)
    assert r.certificates == pytest.approx(0.0156 / 1.06)
    assert r.fixed_per_day * 365 * 1.06 == pytest.approx(15, abs=1e-3)
    p = price_points([MarketPrice(NOON, NOON + timedelta(minutes=15), 0.10)], r)[0]
    assert p.sell == pytest.approx(1.01 * 0.10 - 0.0098, abs=SUM_TOLERANCE)


def test_totalenergies_card_check(table):
    # Card: 0,1024 x BELPEXH + 3,5 (excl. VAT) at 162,40 EUR/MWh = 21,34 c€ incl. 6% VAT
    r = resolve_rates(table, "totalenergies", DEC, country="BE", grid_area="fluvius_west")
    energy = (r.factor * 0.16240 + r.markup_import) * 1.06
    assert round(energy * 100, 2) == 21.34
    # BGE (1,57 c€) is already inside the formula (footnote 0), so certificates are 0
    assert r.certificates == 0.0
    assert set(r.missing) == {"markup_export"}


def test_network_matches_totalenergies_card(table):
    # TotalEnergies card Dec 2026 shows Fluvius West digital afnametarief 6,70 c€ and capacity 60,53 incl. 6% VAT
    r = resolve_rates(table, "totalenergies", DEC, country="BE", grid_area="fluvius_west")
    assert round(r.network * 1.06 * 100, 2) == 6.70
    assert round(r.capacity_eur_per_kw_year * 1.06, 2) == 60.53
    assert round(r.levies * 1.06 * 100, 2) == 4.47


@pytest.mark.parametrize(
    "supplier,belpex,expected_incl",
    [
        ("engie_be", 0.16240, 18.642),  # ENGIE prijsfiche: geschatte jaarprijs afname
        ("luminus", 0.16240, 21.16),  # Luminus: energie + GSC + WKK
        ("frank_energie_be", 0.1686494, 20.6825),  # Frank: verwacht volgens VNR-methode
    ],
)
def test_card_estimates(table, supplier, belpex, expected_incl):
    """The energy part of each card's own estimate, from the table values."""
    r = resolve_rates(table, supplier, DEC, country="BE", grid_area="fluvius_west")
    energy = (r.factor * belpex + r.markup_import) * 1.06 * 100
    assert energy == pytest.approx(expected_incl, abs=0.01)


@pytest.mark.parametrize(
    "supplier,belpex,expected_incl",
    [
        ("ebem", 0.16240, 20.3143),  # Ebem: tariefformule incl. btw op de kaart
        ("ecofix_motion", 0.16240, 18.38),
        ("ecofix_motion_online", 0.16240, 18.17),
        ("energy_knights", 0.16865, 19.15),
        ("trevion", 0.16240, 19.80),
        ("wase_wind", 0.16865, 19.4668),
    ],
)
def test_card_estimates_smaller(table, supplier, belpex, expected_incl):
    r = resolve_rates(table, supplier, DEC, country="BE", grid_area="fluvius_west")
    energy = (r.factor * belpex + r.markup_import) * 1.06 * 100
    assert energy == pytest.approx(expected_incl, abs=0.01)


def test_wase_wind_2027(table):
    """Wase Wind 2027: eigen schatting op de kaart (geschatte Belpex 180,03)."""
    r = resolve_rates(table, "wase_wind", date(2027, 1, 15), country="BE", grid_area="fluvius_west")
    energy = (r.factor * 0.18003 + r.markup_import) * 1.06 * 100
    assert energy == pytest.approx(19.7733, abs=0.01)
    inj = (r.factor_export * 0.0937776 + r.markup_export) * 100
    assert inj == pytest.approx(7.8778, abs=0.01)
    assert r.certificates == pytest.approx(0.0146 / 1.06)
