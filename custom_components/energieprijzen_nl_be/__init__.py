"""Energieprijzen NL/BE."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SERVICE_GET_PRICES
from .coordinator import EnergieprijzenCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

ATTR_ENTRY = "config_entry_id"
ATTR_START = "start"
ATTR_END = "end"

GET_PRICES_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTRY): cv.string,
        vol.Optional(ATTR_START): cv.datetime,
        vol.Optional(ATTR_END): cv.datetime,
    }
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the get_prices service."""

    async def _get_prices(call: ServiceCall) -> ServiceResponse:
        entry = hass.config_entries.async_get_entry(call.data[ATTR_ENTRY])
        if entry is None or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="entry_not_loaded"
            )
        coordinator: EnergieprijzenCoordinator = entry.runtime_data
        start: datetime | None = call.data.get(ATTR_START)
        end: datetime | None = call.data.get(ATTR_END)
        start = dt_util.as_utc(start) if start else None
        end = dt_util.as_utc(end) if end else None
        items: list[dict[str, Any]] = []
        for item, point in zip(
            coordinator.data.buy_attributes["prices"], coordinator.data.all_points()
        ):
            if start and point.end <= start:
                continue
            if end and point.start >= end:
                continue
            items.append(item)
        attrs = coordinator.data.buy_attributes
        return {
            "schema": attrs["schema"],
            "supplier": attrs["supplier"],
            "tariff_checked": attrs["tariff_checked"],
            "tariff_verified": attrs["tariff_verified"],
            "prices": items,
        }

    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_PRICES,
        _get_prices,
        schema=GET_PRICES_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up from a config entry."""
    coordinator = EnergieprijzenCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
