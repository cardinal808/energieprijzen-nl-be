"""Kern 0.19.0: indications from comparison sites and the export floor."""

import copy
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from conftest import DATA
from energieprijzen_core.contract import SUM_TOLERANCE, MarketPrice
from energieprijzen_core.pricing import price_points, resolve_rates
from energieprijzen_core.tariff_table import load_table, validation_errors

DAY = date(2027, 1, 5)
START = datetime(2027, 1, 5, 11, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def table():
    return load_table(DATA)


def hour(price):
    return [MarketPrice(START, START + timedelta(hours=1), price)]


@pytest.mark.parametrize("sid", ["vandebron", "greenchoice", "oxxio", "powerpeers", "eneco", "mega"])
def test_indications_are_listed(table, sid):
    r = resolve_rates(table, sid, DAY, {"markup_import": 0.02})
    assert "markup_export" in r.estimated
    assert "markup_export" not in r.missing
    assert r.markup_export < 0
    tv = table["suppliers"][sid]["contracts"]["dynamic"]["periods"][-1]["markup_export"]
    assert tv["indicative"] is True and tv["verified"] is False
    assert len(tv["indicative_sources"]) >= 2


def test_user_value_replaces_indication(table):
    r = resolve_rates(table, "vandebron", DAY, {"markup_import": 0.02, "markup_export": -0.005})
    assert r.estimated == ()
    assert r.markup_export == pytest.approx(-0.005)


def test_confirmed_values_are_not_listed(table):
    r = resolve_rates(table, "zonneplan", DAY)
    assert r.estimated == ()


def test_indication_needs_sources_and_unverified(table):
    pytest.importorskip("jsonschema")
    broken = copy.deepcopy(table)
    tv = broken["suppliers"]["vandebron"]["contracts"]["dynamic"]["periods"][-1]["markup_export"]
    del tv["indicative_sources"]
    assert validation_errors(broken)
    broken = copy.deepcopy(table)
    tv = broken["suppliers"]["vandebron"]["contracts"]["dynamic"]["periods"][-1]["markup_export"]
    tv["verified"] = True
    assert validation_errors(broken)


def test_min_core_at_least_0_21(table):
    from energieprijzen_core.tariff_table import _version

    assert _version(table["min_core"]) >= (0, 21, 0)


# --- export floor (export_min) for dynamic contracts --------------------------


def _with_floor(table, markup_export, export_vat=False, floor=0.0):
    t = copy.deepcopy(table)
    p = t["suppliers"]["vandebron"]["contracts"]["dynamic"]["periods"][-1]
    p["markup_export"] = {
        "value": markup_export, "unit": "EUR/kWh", "source": "https://example.org",
        "checked": "2026-12-20", "verified": False, "source_incl_vat": False,
    }
    p["export_vat"] = export_vat
    p["export_min"] = floor
    return t


@pytest.mark.parametrize(
    "market, sell",
    # 0.01: the legal 50% of (0.01 + 0.02) lifts the gross 0.01 to 0.015, then the 0.02 fee comes off
    [(0.05, 0.03), (0.02, 0.0), (0.01, 0.005), (-0.04, 0.0)],
)
def test_nl_floor_per_quarter(table, market, sell):
    r = resolve_rates(_with_floor(table, -0.02), "vandebron", DAY, {"markup_import": 0.02})
    pts = price_points(hour(market), r)
    assert len(pts) == 4
    assert pts[0].sell == pytest.approx(sell, abs=SUM_TOLERANCE)


def test_nl_floor_with_export_vat(table):
    r = resolve_rates(_with_floor(table, -0.02, export_vat=True), "vandebron", DAY, {"markup_import": 0.02})
    assert pts_sell(r, -0.03) == pytest.approx(0.0, abs=SUM_TOLERANCE)
    assert pts_sell(r, 0.10) == pytest.approx(0.08 * 1.21, abs=SUM_TOLERANCE)


def pts_sell(r, market):
    return price_points(hour(market), r)[0].sell


def test_no_floor_keeps_negative(table):
    t = _with_floor(table, -0.02)
    del t["suppliers"]["vandebron"]["contracts"]["dynamic"]["periods"][-1]["export_min"]
    r = resolve_rates(t, "vandebron", DAY, {"markup_import": 0.02})
    assert r.export_min is None
    assert pts_sell(r, -0.04) == pytest.approx(-0.06, abs=SUM_TOLERANCE)


def test_budget_thuis_month_rule_not_quarter(table):
    # 0.21.0: Budget Thuis art. 12.1 (26-10-2026) is a monthly rule, not a floor per quarter
    r = resolve_rates(table, "budget_thuis", DAY, {"markup_import": 0.02})
    assert r.export_min is None and r.export_month_floor == 0.0
    assert pts_sell(r, -0.05) == pytest.approx(-0.05, abs=SUM_TOLERANCE)
    assert pts_sell(r, 0.10) == pytest.approx(0.13, abs=SUM_TOLERANCE)  # 30% ZonneBonus, 12:00 local


def test_be_dynamic_floor(table):
    t = copy.deepcopy(table)
    sid = next(
        k for k, s in t["suppliers"].items()
        if s.get("country") == "BE" and "dynamic" in s["contracts"]
        and (s["contracts"]["dynamic"]["periods"][-1].get("markup_export") or {}).get("value") is not None
    )
    p = t["suppliers"][sid]["contracts"]["dynamic"]["periods"][-1]
    area = next(iter(t["countries"]["BE"]["regions"]["VL"]["grid_areas"]))
    without = resolve_rates(t, sid, DAY, country="BE", grid_area=area)
    p["export_min"] = 0.0
    with_floor = resolve_rates(t, sid, DAY, country="BE", grid_area=area)
    assert with_floor.export_min == 0.0
    low = -0.20
    assert price_points(hour(low), without)[0].sell < 0
    assert price_points(hour(low), with_floor)[0].sell == pytest.approx(0.0, abs=SUM_TOLERANCE)


def test_check_sources_skips_indications(table):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import check_sources

    sources = check_sources.collect_sources(json.loads(DATA.read_text()))
    assert "https://www.energievergelijk.nl/dynamisch-energiecontract/zonnepanelen" not in sources


def test_vectors_carry_estimated(table):
    from energieprijzen_core.vectors import build_vectors, check_vectors

    doc = build_vectors(table)
    by = {(v["supplier"], v["date"]): v for v in doc["vectors"] if "estimated" in v}
    assert by[("vandebron", "2027-01-05")]["estimated"] == ["markup_import", "markup_export"]
    assert by[("powerpeers", "2027-01-05")]["estimated"] == ["markup_export"]
    assert by[("powerpeers", "2027-01-05")]["estimated_open"] == ["markup_export"]
    assert by[("vandebron", "2027-01-05")]["estimated_open"] == ["markup_import"]
    assert check_vectors(doc, table) == []
    by[("powerpeers", "2027-01-05")]["estimated"] = []
    assert any("estimated" in e for e in check_vectors(doc, table))


@pytest.mark.parametrize(
    "sid, fields, values",
    [
        ("budget_thuis", ("markup_import",), (0.0179 / 1.21,)),
        ("vandebron", ("markup_import", "markup_export"), (0.0150 / 1.21, -0.0136)),
        ("pure_energie", ("markup_import", "markup_export"), (0.0199 / 1.21, -0.0199)),
        ("eneco", ("markup_export",), (-0.0224,)),
        ("mega", ("markup_export",), (-0.0303,)),
        ("noord_energie", ("markup_export",), (-0.01815,)),
    ],
)
def test_most_recent_site_on_conflict(table, sid, fields, values):
    """29-12-2026: when sites disagree, the most recently updated site is used."""
    user = {"markup_import": 0.02} if sid == "mega" else None  # Mega import is still unknown
    r = resolve_rates(table, sid, DAY, user)
    for f, v in zip(fields, values):
        assert f in r.estimated
        assert getattr(r, f) == pytest.approx(v)
    period = [q for q in table["suppliers"][sid]["contracts"]["dynamic"]["periods"] if q["from"] <= str(DAY)][-1]
    for f in fields:
        tv = period[f]
        assert tv["indicative"] and len(tv["indicative_sources"]) >= 2
        if tv["checked"] == "2026-12-29":  # set under the most-recent rule: spread is in the note
            assert "Spreiding" in tv["note"]


# --- 0.20.0: agreeing sites vs. a proposal open for the user ------------------


AGREE = {("vandebron", "markup_export"), ("greenchoice", "markup_export"), ("oxxio", "markup_export")}


def _indications(table):
    for sid, s in table["suppliers"].items():
        for c in s["contracts"].values():
            for q in c["periods"]:
                for f, tv in q.items():
                    if isinstance(tv, dict) and tv.get("indicative"):
                        yield sid, q["from"], f, tv


def test_every_indication_has_agree_and_spread(table):
    found = list(_indications(table))
    assert len(found) == 11
    for sid, _, f, tv in found:
        assert tv["indicative_agree"] == ((sid, f) in AGREE), (sid, f)
        vals = tv["indicative_values"]
        assert len(vals) >= 2
        assert {v["source"] for v in vals} == set(tv["indicative_sources"])
        if tv["indicative_agree"]:
            # all sites name the same amount (rounded to 0,01 ct)
            assert len({round(v["value"], 4) for v in vals}) == 1, (sid, f)
        else:
            assert len({round(v["value"], 4) for v in vals}) > 1, (sid, f)
            newest = max(vals, key=lambda v: v["date"])
            # the newest site may round (Noord: 1,8 ct = 1,815 ct at the site one step older)
            assert tv["value"] == pytest.approx(newest["value"], abs=0.0002), (sid, f)


def test_open_fields_in_rates(table):
    day = date(2027, 1, 10)
    r = resolve_rates(table, "vandebron", day)
    assert r.estimated == ("markup_import", "markup_export")
    assert r.estimated_open == ("markup_import",)  # import: sites disagree; export: all agree
    r = resolve_rates(table, "greenchoice", day, {"markup_import": 0.02})
    assert r.estimated == ("markup_export",) and r.estimated_open == ()
    # a user value removes the field from both lists
    r = resolve_rates(table, "vandebron", day, {"markup_import": 0.018})
    assert r.estimated == ("markup_export",) and r.estimated_open == ()


def test_agree_and_values_required(table):
    pytest.importorskip("jsonschema")
    for key in ("indicative_agree", "indicative_values"):
        broken = copy.deepcopy(table)
        tv = broken["suppliers"]["eneco"]["contracts"]["dynamic"]["periods"][-1]["markup_export"]
        del tv[key]
        assert validation_errors(broken), key
