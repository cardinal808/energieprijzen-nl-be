"""Sensors, service and error handling with mocked ENTSO-E prices."""

from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import ConfigEntryState  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from custom_components.energieprijzen_nl_be.const import DOMAIN  # noqa: E402
from custom_components.energieprijzen_nl_be.core.entsoe import (  # noqa: E402
    EntsoeAuthError,
    MarketPrice,
)

FETCH = "custom_components.energieprijzen_nl_be.coordinator.fetch_day_ahead"
AMS = ZoneInfo("Europe/Amsterdam")
EB = 0.09161


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def _market(day: datetime, n: int = 96, base: float = 0.10) -> list[MarketPrice]:
    start = day.replace(hour=0, minute=0)
    return [
        MarketPrice(start + timedelta(minutes=15 * i), start + timedelta(minutes=15 * (i + 1)), base + i / 1000)
        for i in range(n)
    ]


def _entry(supplier="zonneplan", options=None):
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=f"NL_{supplier}_dynamic",
        title=supplier,
        data={"country": "NL", "supplier": supplier, "api_key": "secret", "contract": "dynamic"},
        options=options or {},
    )


@pytest.fixture
def frozen(freezer):
    now = datetime(2026, 12, 1, 10, 7, tzinfo=AMS)
    freezer.move_to(now)
    return now


async def _setup(hass, entry, prices):
    entry.add_to_hass(hass)
    with patch(FETCH, return_value=prices):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


def _entity(hass, entry, kind):
    return er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_{kind}")


async def test_zonneplan_sensors(hass, frozen):
    entry = _entry()
    await _setup(hass, entry, _market(frozen))
    # 10:07 local = quarter index 40
    market = 0.10 + 40 / 1000
    buy = hass.states.get(_entity(hass, entry, "buy"))
    sell = hass.states.get(_entity(hass, entry, "sell"))
    assert float(buy.state) == pytest.approx((market + 0.02 / 1.21 + EB) * 1.21, abs=1e-6)
    assert float(sell.state) == pytest.approx(market + 0.02 + 0.1 * (market + 0.02), abs=1e-6)
    assert buy.attributes["schema"] == 1
    assert buy.attributes["supplier"] == "zonneplan"
    assert buy.attributes["market_source"] == "entsoe"
    assert buy.attributes["tariff_verified"] is False
    assert len(buy.attributes["prices"]) == 96
    assert buy.attributes["prices"][40]["sell_in_saldo"] == pytest.approx(float(buy.state), abs=1e-6)
    assert buy.attributes["tomorrow_complete"] is False
    assert buy.attributes["unit_of_measurement"] == "€/kWh"
    assert set(sell.attributes) >= {"schema", "supplier", "raw_today", "raw_tomorrow"}
    assert "prices" not in sell.attributes


async def test_hourly_supplier_and_tomorrow(hass, frozen):
    entry = _entry("anwb_energie")
    tomorrow = frozen + timedelta(days=1)
    await _setup(hass, entry, _market(frozen) + _market(tomorrow))
    buy = hass.states.get(_entity(hass, entry, "buy"))
    assert buy.attributes["resolution_minutes"] == 60
    assert buy.attributes["tomorrow_complete"] is True
    assert len(buy.attributes["raw_tomorrow"]) == 96
    q = buy.attributes["prices"][40:44]
    assert len({p["market"] for p in q}) == 1  # one hourly price over 4 quarters


async def test_missing_amount_retries_setup(hass, frozen):
    entry = _entry("tibber")
    await _setup_fail(hass, entry, _market(frozen))
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def _setup_fail(hass, entry, prices):
    entry.add_to_hass(hass)
    with patch(FETCH, return_value=prices):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


async def test_user_amounts_make_null_supplier_work(hass, frozen):
    entry = _entry("tibber", {"markup_import": 0.0242, "markup_export": 0.0})
    await _setup(hass, entry, _market(frozen))
    assert entry.state is ConfigEntryState.LOADED


async def test_auth_error_starts_reauth(hass, frozen):
    entry = _entry()
    entry.add_to_hass(hass)
    with patch(FETCH, side_effect=EntsoeAuthError("nope")):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == "reauth" for f in flows)


async def test_get_prices_service(hass, frozen):
    entry = _entry()
    await _setup(hass, entry, _market(frozen))
    start = frozen.replace(minute=0)
    resp = await hass.services.async_call(
        DOMAIN,
        "get_prices",
        {"config_entry_id": entry.entry_id, "start": start, "end": start + timedelta(hours=1)},
        blocking=True,
        return_response=True,
    )
    assert resp["schema"] == 1
    assert len(resp["prices"]) == 4
    assert {"buy", "sell", "buy_parts", "sell_parts"} <= set(resp["prices"][0])
