"""The options step that selects which appliance blueprints are installed."""

from pathlib import Path

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.config_flow_handler import TibberPricesConfigFlowHandler
from custom_components.tibber_prices.const import DOMAIN
from custom_components.tibber_prices.utils.blueprints import async_load_selection
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType


@pytest.mark.integration
async def test_the_selection_is_installed_and_can_be_emptied_again(hass: HomeAssistant, tmp_path: Path) -> None:
    """An emptied list must not fall back to what was selected before."""
    hass.config.config_dir = str(tmp_path)
    plug = tmp_path / "blueprints" / "automation" / DOMAIN / "appliance_smart_plug.yaml"
    entry = MockConfigEntry(domain=DOMAIN, minor_version=TibberPricesConfigFlowHandler.MINOR_VERSION)
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "blueprints"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"blueprints": ["appliance_smart_plug"]}
    )
    assert result["type"] is FlowResultType.MENU
    assert plug.is_file()

    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "blueprints"})
    await hass.config_entries.options.async_configure(result["flow_id"], {})

    assert not plug.exists()
    assert await async_load_selection(hass) == []
