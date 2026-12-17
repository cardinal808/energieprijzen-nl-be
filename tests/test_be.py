"""BE in the table (P5a): Flemish grid areas with capacity tariff, BE suppliers.

The BE pricing rules (formula a x Belpex + b, levies per region) follow in
P5b. Until then a BE supplier must never be computed with the NL rules.
"""

from datetime import date

import pytest

from conftest import DATA

from energieprijzen_core.pricing import resolve_rates
from energieprijzen_core.tariff_table import WrongCountry, load_table, validation_errors

# Published minimum contribution (EUR/year, excl. VAT) per grid area: the
# tariff lists of the Vlaamse Nutsregulator. Minimum = 2,5 kW x tariff.
MINIMUM = {
    "fluvius_antwerpen": (123.51, 134.66),
    "fluvius_halle_vilvoorde": (140.11, 149.43),
    "fluvius_imewo": (135.50, 143.90),
    "fluvius_kempen": (140.52, 153.11),
    "fluvius_limburg": (122.62, 135.52),
    "fluvius_midden_vlaanderen": (125.31, 139.20),
    "fluvius_west": (142.75, 156.13),
    "fluvius_zenne_dijle": (140.31, 147.15),
}


@pytest.fixture(scope="module")
def table():
    return load_table(DATA)


def test_table_still_valid(table):
    assert validation_errors(table) == []


def test_flemish_grid_areas(table):
    areas = table["countries"]["BE"]["regions"]["VL"]["grid_areas"]
    assert set(areas) == set(MINIMUM)
    for key, area in areas.items():
        assert area["operator"] == "Fluvius"
        assert area["name"].startswith("Fluvius ")
        periods = area["capacity_tariff"]
        assert [p["from"] for p in periods] == ["2026-01-01", "2027-01-01"]
        for period, minimum in zip(periods, MINIMUM[key]):
            rate = period["eur_per_kw_year"]
            assert rate["source_incl_vat"] is False
            assert rate["source"].startswith("https://assets.vlaamsenutsregulator.be/")
            assert period["min_kw"]["value"] == 2.5
            # the published minimum is 2,5 kW at the published rate
            assert round(2.5 * rate["value"], 2) == pytest.approx(minimum, abs=0.01), key
            assert 45 < rate["value"] < 70


def test_be_suppliers_are_be(table):
    be = {k: s for k, s in table["suppliers"].items() if s["country"] == "BE"}
    assert len(be) >= 20
    assert "eneco_be" in be and "eneco" not in be
    for key, s in be.items():
        assert any(c["periods"] for c in s["contracts"].values()), key


def test_be_supplier_never_with_nl_rules(table):
    for key, s in table["suppliers"].items():
        if s["country"] == "BE":
            with pytest.raises(WrongCountry):
                resolve_rates(table, key, date(2026, 12, 15))


def test_nl_supplier_not_with_be_rules(table):
    with pytest.raises(WrongCountry):
        resolve_rates(table, "zonneplan", date(2026, 12, 15), country="BE")


def test_eneco_be_from_own_tariff_card(table):
    period = table["suppliers"]["eneco_be"]["contracts"]["dynamic"]["periods"][0]
    assert period["from"] == "2026-12-01"
    assert period["factor"]["value"] == 1.02
    assert period["markup_import"]["value"] == 0.01027
    assert period["markup_import"]["source_incl_vat"] is False
    assert period["markup_export"]["value"] == -0.013
    assert period["fixed_per_day"]["value"] * 365 == pytest.approx(100, abs=0.001)
    for field in ("markup_import", "markup_export", "fixed_per_day"):
        assert "cdn.eneco.be" in period[field]["source"]


def test_unknown_be_values_stay_null(table):
    # Values come only from the supplier's own tariff card; comparison sites are no source.
    period = table["suppliers"]["servolt_energie"]["contracts"]["dynamic"]["periods"][0]
    for field in ("markup_import", "markup_export", "fixed_per_day"):
        assert period[field]["value"] is None
