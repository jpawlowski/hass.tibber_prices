"""The Chart Data Export info step shows its status text in the user's language."""

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.config_flow_handler import TibberPricesConfigFlowHandler
from custom_components.tibber_prices.const import DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType


@pytest.mark.integration
@pytest.mark.parametrize(
    ("language", "expected"),
    [
        pytest.param("en", "Status: Sensor is disabled", id="english"),
        pytest.param("de", "Status: Sensor ist deaktiviert", id="german"),
    ],
)
async def test_status_of_a_disabled_sensor_is_translated(hass: HomeAssistant, language: str, expected: str) -> None:
    """Without the sensor enabled, the step explains how to enable it, translated."""
    hass.config.language = language
    entry = MockConfigEntry(domain=DOMAIN, minor_version=TibberPricesConfigFlowHandler.MINOR_VERSION)
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "chart_data_export"})

    assert result["type"] is FlowResultType.FORM
    assert expected in result["description_placeholders"]["sensor_status_info"]
