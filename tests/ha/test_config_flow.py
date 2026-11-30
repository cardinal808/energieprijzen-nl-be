"""Config flow tests. Need pytest-homeassistant-custom-component (CI job 'ha')."""

import json
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.data_entry_flow import FlowResultType, InvalidData  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from conftest import FIXTURES  # noqa: E402
from custom_components.energieprijzen_nl_be.const import DOMAIN  # noqa: E402

FLOW = "custom_components.energieprijzen_nl_be.config_flow"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def key_ok():
    with patch(f"{FLOW}.validate_api_key", return_value=None) as m:
        yield m


@pytest.fixture(autouse=True)
def no_setup():
    with patch("custom_components.energieprijzen_nl_be.async_setup_entry", return_value=True):
        yield


@pytest.fixture
def example_table():
    return json.loads((FIXTURES / "tariffs_example.json").read_text(encoding="utf-8"))


async def _start(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return result


USER = {"country": "NL", "supplier": "custom", "api_key": "secret"}


async def test_custom_supplier_asks_all_amounts(hass):
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER)
    assert result["step_id"] == "amounts"

    with pytest.raises(InvalidData):
        await hass.config_entries.flow.async_configure(result["flow_id"], {"markup_import": 0.02})

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"markup_import": 0.02, "markup_export": -0.01}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {**USER, "contract": "dynamic"}
    assert result["options"] == {"markup_import": 0.02, "markup_export": -0.01}


async def test_invalid_key_shows_error(hass, key_ok):
    key_ok.return_value = "invalid_auth"
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_table_supplier_only_null_field_required(hass, example_table):
    with patch(f"{FLOW}.load_bundled", return_value=example_table):
        result = await _start(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**USER, "supplier": "voorbeeld"}
        )
        assert result["step_id"] == "amounts"
        assert result["description_placeholders"] == {"required": "markup_export"}
        with pytest.raises(InvalidData):
            await hass.config_entries.flow.async_configure(result["flow_id"], {})
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"markup_export": -0.015}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Voorbeeld Energie"
    assert result["options"] == {"markup_export": -0.015}


async def test_bundled_table_lists_core_suppliers(hass):
    result = await _start(hass)
    schema = result["data_schema"].schema
    supplier_key = next(k for k in schema if k == "supplier")
    values = {o["value"] for o in schema[supplier_key].config["options"]}
    assert {"zonneplan", "anwb_energie", "tibber", "frank_energie"} <= values


async def test_duplicate_aborts(hass):
    MockConfigEntry(domain=DOMAIN, unique_id="NL_custom_dynamic").add_to_hass(hass)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"markup_import": 0.02, "markup_export": 0.0}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_updates_key(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="NL_custom_dynamic",
        data={**USER, "contract": "dynamic"},
    )
    entry.add_to_hass(hass)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    with patch("homeassistant.config_entries.ConfigEntries.async_reload", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"api_key": "new"}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["api_key"] == "new"


async def test_options_flow_overrides(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="NL_custom_dynamic",
        data={**USER, "contract": "dynamic"},
        options={"markup_import": 0.02, "markup_export": 0.0},
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"markup_import": 0.018, "markup_export": -0.01}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {"markup_import": 0.018, "markup_export": -0.01}
