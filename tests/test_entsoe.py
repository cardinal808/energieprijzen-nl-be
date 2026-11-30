"""ENTSO-E day-ahead parsing."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from conftest import FIXTURES
from energieprijzen_core.entsoe import EntsoeError, parse_day_ahead, request_params

UTC = timezone.utc


def test_request_params_utc():
    ams = ZoneInfo("Europe/Amsterdam")
    start = datetime(2026, 11, 30, tzinfo=ams)
    params = request_params("TOKEN", "NL", start, start + timedelta(days=2))
    assert params["documentType"] == "A44"
    assert params["in_Domain"] == params["out_Domain"] == "10YNL----------L"
    assert params["periodStart"] == "202611292300"
    assert params["periodEnd"] == "202612012300"


def test_parse_quarters_hours_and_gaps():
    prices = parse_day_ahead((FIXTURES / "entsoe_a44_nl.xml").read_text())
    assert [p.start.isoformat() for p in prices[:4]] == [
        "2026-11-29T23:00:00+00:00",
        "2026-11-29T23:15:00+00:00",
        "2026-11-29T23:30:00+00:00",
        "2026-11-29T23:45:00+00:00",
    ]
    # EUR/MWh -> EUR/kWh, missing position 2 repeats position 1.
    assert [p.price for p in prices[:4]] == [0.1, 0.1, -0.0255, 0.0]
    hourly = prices[4:]
    assert [p.end - p.start for p in hourly] == [timedelta(hours=1)] * 2
    assert [p.price for p in hourly] == [0.08, 0.12]


def test_no_data_acknowledgement_is_empty():
    xml = """<Acknowledgement_MarketDocument xmlns="urn:x">
      <Reason><code>999</code><text>No matching data found</text></Reason>
    </Acknowledgement_MarketDocument>"""
    assert parse_day_ahead(xml) == []


def test_other_acknowledgement_raises():
    xml = """<Acknowledgement_MarketDocument>
      <Reason><code>999X</code><text>bad request</text></Reason>
    </Acknowledgement_MarketDocument>"""
    with pytest.raises(EntsoeError):
        parse_day_ahead(xml)
