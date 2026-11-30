"""Config flow for energieprijzen_nl_be.

Steps:
1. user: country, supplier (from the tariff table, or "custom") and the
   ENTSO-E API key. The key is checked with one request.
2. amounts: asked when the supplier is "custom" or when the table has no
   value (null) for a field. Fields the table does know are optional and,
   when filled in, override the table.

The options flow lets the user change their own amounts at any time.
Reauth asks for a new API key when ENTSO-E refuses the old one.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import fetch_day_ahead
from .const import (
    CONF_API_KEY,
    CONF_CONTRACT,
    CONF_COUNTRY,
    CONF_SUPPLIER,
    CONTRACT_DYNAMIC,
    COUNTRIES,
    DOMAIN,
    SUPPLIER_CUSTOM,
    TIMEZONE,
    USER_FIELDS,
)
from .core.entsoe import EntsoeAuthError, EntsoeError
from .core.tariff_table import active_period, load_bundled, missing_fields

AMOUNT_SELECTOR = selector.NumberSelector(
    selector.NumberSelectorConfig(
        min=-1.0,
        max=1.0,
        step="any",
        mode=selector.NumberSelectorMode.BOX,
        unit_of_measurement="€/kWh",
    )
)
KEY_SELECTOR = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)


async def validate_api_key(hass: HomeAssistant, token: str, country: str) -> str | None:
    """Return an error key, or None if the key works."""
    tz = ZoneInfo(TIMEZONE)
    start = datetime.combine(date.today(), datetime.min.time(), tz)
    try:
        await fetch_day_ahead(
            async_get_clientsession(hass), token, country, start, start + timedelta(days=1)
        )
    except EntsoeAuthError:
        return "invalid_auth"
    except EntsoeError:
        return "cannot_connect"
    return None


def _suppliers_for(table: dict[str, Any], country: str) -> dict[str, str]:
    return {
        key: s["name"]
        for key, s in sorted(table["suppliers"].items())
        if s["country"] == country and CONTRACT_DYNAMIC in s["contracts"]
    }


def _required_fields(table: dict[str, Any], supplier: str) -> list[str]:
    """Fields the user must fill in for this supplier."""
    if supplier == SUPPLIER_CUSTOM or supplier not in table["suppliers"]:
        return list(USER_FIELDS)
    periods = table["suppliers"][supplier]["contracts"][CONTRACT_DYNAMIC]["periods"]
    period = active_period(periods, date.today())
    if period is None:
        return list(USER_FIELDS)
    return missing_fields(period, USER_FIELDS)


def _amounts_schema(required: list[str], defaults: dict[str, Any]) -> vol.Schema:
    fields: dict[Any, Any] = {}
    for f in USER_FIELDS:
        default = defaults.get(f)
        if f in required:
            key = vol.Required(f) if default is None else vol.Required(f, default=default)
        else:
            key = vol.Optional(f, description={"suggested_value": default})
        fields[key] = AMOUNT_SELECTOR
    return vol.Schema(fields)


class EnergieprijzenConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1

    def __init__(self) -> None:
        self._table: dict[str, Any] | None = None
        self._data: dict[str, Any] = {}

    async def _async_table(self) -> dict[str, Any]:
        if self._table is None:
            self._table = await self.hass.async_add_executor_job(load_bundled)
        return self._table

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        table = await self._async_table()
        errors: dict[str, str] = {}
        if user_input is not None:
            error = await validate_api_key(
                self.hass, user_input[CONF_API_KEY], user_input[CONF_COUNTRY]
            )
            if error:
                errors["base"] = error
            else:
                self._data = {**user_input, CONF_CONTRACT: CONTRACT_DYNAMIC}
                return await self.async_step_amounts()

        options = [
            selector.SelectOptionDict(
                value=SUPPLIER_CUSTOM, label="Andere aanbieder / Other supplier"
            )
        ]
        for country in COUNTRIES:
            for key, name in _suppliers_for(table, country).items():
                options.append(
                    selector.SelectOptionDict(value=key, label=f"{name} ({country})")
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_COUNTRY, default="NL"): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=COUNTRIES)
                ),
                vol.Required(CONF_SUPPLIER, default=SUPPLIER_CUSTOM): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=options)
                ),
                vol.Required(CONF_API_KEY): KEY_SELECTOR,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_amounts(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        table = await self._async_table()
        supplier = self._data[CONF_SUPPLIER]
        required = _required_fields(table, supplier)

        if user_input is not None:
            amounts = {k: v for k, v in user_input.items() if v is not None}
            await self.async_set_unique_id(
                f"{self._data[CONF_COUNTRY]}_{supplier}_{self._data[CONF_CONTRACT]}"
            )
            self._abort_if_unique_id_configured()
            title = (
                table["suppliers"][supplier]["name"]
                if supplier in table["suppliers"]
                else "Eigen aanbieder"
            )
            return self.async_create_entry(title=title, data=self._data, options=amounts)

        return self.async_show_form(
            step_id="amounts",
            data_schema=_amounts_schema(required, {}),
            description_placeholders={"required": ", ".join(required) or "-"},
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            error = await validate_api_key(
                self.hass, user_input[CONF_API_KEY], entry.data[CONF_COUNTRY]
            )
            if error:
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_API_KEY: user_input[CONF_API_KEY]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_API_KEY): KEY_SELECTOR}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return EnergieprijzenOptionsFlow()


class EnergieprijzenOptionsFlow(OptionsFlow):
    """Change the user's own amounts (they override the table)."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        table = await self.hass.async_add_executor_job(load_bundled)
        required = _required_fields(table, self.config_entry.data[CONF_SUPPLIER])
        if user_input is not None:
            return self.async_create_entry(
                data={k: v for k, v in user_input.items() if v is not None}
            )
        return self.async_show_form(
            step_id="init",
            data_schema=_amounts_schema(required, dict(self.config_entry.options)),
        )
