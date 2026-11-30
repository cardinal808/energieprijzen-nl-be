"""Config flow for energieprijzen_nl_be.

Steps:
1. user: country and supplier (from the tariff table, or "custom").
2. amounts: asked when the supplier is "custom" or when the table has no
   value (null) for a field. Fields the table does know are optional and,
   when filled in, override the table.

The options flow lets the user change their own amounts at any time.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_CONTRACT,
    CONF_COUNTRY,
    CONF_SUPPLIER,
    CONTRACT_DYNAMIC,
    COUNTRIES,
    DOMAIN,
    SUPPLIER_CUSTOM,
    USER_FIELDS,
)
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


def _suppliers_for(table: dict[str, Any], country: str) -> dict[str, str]:
    return {
        key: s["name"]
        for key, s in sorted(table["suppliers"].items())
        if s["country"] == country and CONTRACT_DYNAMIC in s["contracts"]
    }


def _required_fields(table: dict[str, Any], supplier: str) -> list[str]:
    """Fields the user must fill in for this supplier."""
    if supplier == SUPPLIER_CUSTOM:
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
        if user_input is not None:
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
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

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
                else supplier
            )
            return self.async_create_entry(title=title, data=self._data, options=amounts)

        return self.async_show_form(
            step_id="amounts",
            data_schema=_amounts_schema(required, {}),
            description_placeholders={"required": ", ".join(required) or "-"},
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
        supplier = self.config_entry.data[CONF_SUPPLIER]
        required = (
            _required_fields(table, supplier)
            if supplier == SUPPLIER_CUSTOM or supplier in table["suppliers"]
            else list(USER_FIELDS)
        )
        if user_input is not None:
            return self.async_create_entry(
                data={k: v for k, v in user_input.items() if v is not None}
            )
        return self.async_show_form(
            step_id="init",
            data_schema=_amounts_schema(required, dict(self.config_entry.options)),
        )
