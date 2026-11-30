"""Sensors: all-in import (afname) and export (teruglevering) price now."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CURRENCY_EURO, UnitOfEnergy
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import EnergieprijzenCoordinator
from .core.contract import UNRECORDED_ATTRIBUTES

UNIT = f"{CURRENCY_EURO}/{UnitOfEnergy.KILO_WATT_HOUR}"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: EnergieprijzenCoordinator = entry.runtime_data
    async_add_entities(
        [
            PriceSensor(coordinator, entry, "buy"),
            PriceSensor(coordinator, entry, "sell"),
        ]
    )


class PriceSensor(CoordinatorEntity[EnergieprijzenCoordinator], SensorEntity):
    """All-in price for the current quarter."""

    _attr_has_entity_name = True
    _attr_native_unit_of_measurement = UNIT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 4
    _unrecorded_attributes = UNRECORDED_ATTRIBUTES

    def __init__(self, coordinator: EnergieprijzenCoordinator, entry: ConfigEntry, kind: str) -> None:
        super().__init__(coordinator)
        self._kind = kind
        self._attr_translation_key = kind
        self._attr_unique_id = f"{entry.entry_id}_{kind}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        # Prices change every quarter hour: refresh the state on the boundary.
        self.async_on_remove(
            async_track_time_change(self.hass, self._tick, minute=[0, 15, 30, 45], second=1)
        )

    @callback
    def _tick(self, _now) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> float | None:
        data = self.coordinator.data
        if data is None:
            return None
        point = data.current(dt_util.utcnow())
        if point is None:
            return None
        return round(point.buy if self._kind == "buy" else point.sell, 6)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        data = self.coordinator.data
        if data is None:
            return None
        return data.buy_attributes if self._kind == "buy" else data.sell_attributes
