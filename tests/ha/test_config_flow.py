"""Config flow tests. Need pytest-homeassistant-custom-component (CI job 'ha')."""

import json
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.data_entry_flow import FlowResultType, InvalidData  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from conftest import FIXTURES  # noqa: E402
from custom_components.energieprijzen_nl_be.const import DOMAIN  # noqa: E402

FLOW_MODULE = "custom_components.energieprijzen_nl_be.config_flow.load_bundled"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def example_table():
    return json.loads((FIXTURES / "tariffs_example.json").read_text(encoding="utf-8"))


async def _start(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return result


async def test_custom_supplier_asks_all_amounts(hass):
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"country": "NL", "supplier": "custom"}
    )
    assert result["step_id"] == "amounts"

    with pytest.raises(InvalidData):
        await hass.config_entries.flow.async_configure(
            result["flow_id"], {"markup_import": 0.02}
        )

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"markup_import": 0.02, "markup_export": -0.01}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"country": "NL", "supplier": "custom", "contract": "dynamic"}
    assert result["options"] == {"markup_import": 0.02, "markup_export": -0.01}


async def test_table_supplier_only_null_field_required(hass, example_table):
    with patch(FLOW_MODULE, return_value=example_table):
        result = await _start(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"country": "NL", "supplier": "voorbeeld"}
        )
        assert result["step_id"] == "amounts"
        assert result["description_placeholders"] == {"required": "markup_export"}

        # markup_export is null in the table: required.
        with pytest.raises(InvalidData):
            await hass.config_entries.flow.async_configure(result["flow_id"], {})

        # markup_import is known: optional, so only markup_export is given.
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"markup_export": -0.015}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Voorbeeld Energie"
    assert result["options"] == {"markup_export": -0.015}


async def test_duplicate_aborts(hass):
    MockConfigEntry(domain=DOMAIN, unique_id="NL_custom_dynamic").add_to_hass(hass)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"country": "NL", "supplier": "custom"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"markup_import": 0.02, "markup_export": 0.0}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_flow_overrides(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="NL_custom_dynamic",
        data={"country": "NL", "supplier": "custom", "contract": "dynamic"},
        options={"markup_import": 0.02, "markup_export": 0.0},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"markup_import": 0.018, "markup_export": -0.01}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {"markup_import": 0.018, "markup_export": -0.01}
