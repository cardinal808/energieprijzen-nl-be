"""Coordinator: market prices from ENTSO-E, all-in prices per quarter."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import fetch_day_ahead
from .const import (
    CONF_API_KEY,
    CONF_COUNTRY,
    CONF_SUPPLIER,
    DOMAIN,
    MARKET_REFRESH,
    MARKET_SOURCE_ENTSOE,
    TIMEZONE,
    TOMORROW_AFTER_HOUR,
    UPDATE_INTERVAL,
    USER_FIELDS,
)
from .core.contract import (
    PricePoint,
    build_buy_attributes,
    build_sell_attributes,
    quarters_in_day,
)
from .core.entsoe import EntsoeAuthError, EntsoeError, MarketPrice
from .core.pricing import SupplierRates, price_points, resolve_rates, sell_in_saldo
from .core.tariff_table import ValueMissing, load_bundled

_LOGGER = logging.getLogger(__name__)
TZ = ZoneInfo(TIMEZONE)


@dataclass
class PriceData:
    today: list[PricePoint]
    tomorrow: list[PricePoint]
    rates_today: SupplierRates
    rates_tomorrow: SupplierRates | None
    tomorrow_complete: bool
    buy_attributes: dict[str, Any]
    sell_attributes: dict[str, Any]

    def current(self, now: datetime) -> PricePoint | None:
        for p in self.today + self.tomorrow:
            if p.start <= now < p.end:
                return p
        return None

    def all_points(self) -> list[PricePoint]:
        return self.today + self.tomorrow


class EnergieprijzenCoordinator(DataUpdateCoordinator[PriceData]):
    """Fetch market prices and compute all-in prices."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=UPDATE_INTERVAL,
        )
        self._market: list[MarketPrice] = []
        self._market_fetched: datetime | None = None
        self._table: dict[str, Any] | None = None

    @property
    def supplier(self) -> str:
        return self.config_entry.data[CONF_SUPPLIER]

    @property
    def country(self) -> str:
        return self.config_entry.data[CONF_COUNTRY]

    def _user_values(self) -> dict[str, float]:
        return {k: v for k, v in self.config_entry.options.items() if k in USER_FIELDS}

    def _needs_market(self, now: datetime, today: date) -> bool:
        if self._market_fetched is None:
            return True
        if now - self._market_fetched > MARKET_REFRESH:
            return True
        tomorrow_start = datetime.combine(today + timedelta(days=1), datetime.min.time(), TZ)
        have_tomorrow = any(p.start >= tomorrow_start for p in self._market)
        return not have_tomorrow and now.astimezone(TZ).hour >= TOMORROW_AFTER_HOUR

    async def _async_update_data(self) -> PriceData:
        if self._table is None:
            self._table = await self.hass.async_add_executor_job(load_bundled)

        now = dt_util.utcnow()
        today = now.astimezone(TZ).date()
        day_start = datetime.combine(today, datetime.min.time(), TZ)
        day_end = day_start + timedelta(days=2)

        if self._needs_market(now, today):
            try:
                self._market = await fetch_day_ahead(
                    async_get_clientsession(self.hass),
                    self.config_entry.data[CONF_API_KEY],
                    self.country,
                    day_start,
                    day_end,
                )
                self._market_fetched = now
            except EntsoeAuthError as err:
                raise ConfigEntryAuthFailed(str(err)) from err
            except EntsoeError as err:
                if not self._market:
                    raise UpdateFailed(f"ENTSO-E: {err}") from err
                _LOGGER.warning("ENTSO-E update failed, using cached prices: %s", err)

        tomorrow = today + timedelta(days=1)
        tomorrow_start = datetime.combine(tomorrow, datetime.min.time(), TZ)
        market_today = [p for p in self._market if day_start <= p.start < tomorrow_start]
        market_tomorrow = [p for p in self._market if p.start >= tomorrow_start]

        user = self._user_values()
        try:
            rates_today = resolve_rates(self._table, self.supplier, today, user, country=self.country)
            rates_tomorrow = (
                resolve_rates(self._table, self.supplier, tomorrow, user, country=self.country)
                if market_tomorrow
                else None
            )
        except ValueMissing as err:
            raise UpdateFailed(
                f"Bedrag ontbreekt: {err.field}. Vul het in via Configureren."
            ) from err

        pts_today = price_points(market_today, rates_today)
        pts_tomorrow = price_points(market_tomorrow, rates_tomorrow) if rates_tomorrow else []
        complete = len(pts_tomorrow) == quarters_in_day(tomorrow, TZ)

        meta = list(rates_today.meta) + (list(rates_tomorrow.meta) if rates_tomorrow else [])
        buy_attrs = build_buy_attributes(
            supplier=self.supplier,
            country=self.country,
            today=pts_today,
            tomorrow=pts_tomorrow,
            market_source=MARKET_SOURCE_ENTSOE,
            tariff_values=meta,
            resolution_minutes=rates_today.resolution_minutes,
            tomorrow_complete=complete,
        )
        rates_by_point = [rates_today] * len(pts_today) + [rates_tomorrow] * len(pts_tomorrow)
        for item, point, rates in zip(buy_attrs["prices"], pts_today + pts_tomorrow, rates_by_point):
            item["sell_in_saldo"] = sell_in_saldo(point, rates)

        sell_attrs = build_sell_attributes(
            supplier=self.supplier,
            today=pts_today,
            tomorrow=pts_tomorrow,
            tariff_values=meta,
        )
        return PriceData(
            today=pts_today,
            tomorrow=pts_tomorrow,
            rates_today=rates_today,
            rates_tomorrow=rates_tomorrow,
            tomorrow_complete=complete,
            buy_attributes=buy_attrs,
            sell_attributes=sell_attrs,
        )
