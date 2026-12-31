"""The options flow knows the home's currency, loaded or not."""

from unittest.mock import Mock

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.config_flow_handler import TibberPricesConfigFlowHandler
from custom_components.tibber_prices.const import (
    CONF_CURRENCY_DISPLAY_MODE,
    DISPLAY_MODE_BASE,
    DISPLAY_MODE_SUBUNIT,
    DOMAIN,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType


async def _reset_to_defaults(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Walk the options flow through its factory reset."""
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "reset_to_defaults"})
    await hass.config_entries.options.async_configure(result["flow_id"], {"confirm_reset": True})


@pytest.mark.integration
@pytest.mark.parametrize(
    ("currency", "expected"),
    [
        pytest.param("NOK", DISPLAY_MODE_BASE, id="nok-in-kroner"),
        pytest.param("EUR", DISPLAY_MODE_SUBUNIT, id="eur-in-cent"),
    ],
)
async def test_reset_takes_the_display_unit_of_the_home_currency(
    hass: HomeAssistant, currency: str, expected: str
) -> None:
    """A factory reset picks the display unit that fits the currency the loaded home's prices carry."""
    entry = MockConfigEntry(
        domain=DOMAIN, minor_version=TibberPricesConfigFlowHandler.MINOR_VERSION, state=ConfigEntryState.LOADED
    )
    entry.runtime_data = Mock(coordinator=Mock(data={"currency": currency}))
    entry.add_to_hass(hass)

    await _reset_to_defaults(hass, entry)

    assert entry.options[CONF_CURRENCY_DISPLAY_MODE] == expected


@pytest.mark.integration
@pytest.mark.parametrize(
    ("home_data", "expected"),
    [
        pytest.param({"address": {"country": "NO"}}, DISPLAY_MODE_BASE, id="norwegian-home"),
        pytest.param({}, DISPLAY_MODE_SUBUNIT, id="unknown-home"),
    ],
)
async def test_reset_of_an_entry_that_is_not_loaded_uses_the_stored_home(
    hass: HomeAssistant, home_data: dict, expected: str
) -> None:
    """Without prices, the home stored at setup decides; with nothing known, the general default applies."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        minor_version=TibberPricesConfigFlowHandler.MINOR_VERSION,
        state=ConfigEntryState.NOT_LOADED,
        data={"home_data": home_data},
    )
    entry.add_to_hass(hass)

    await _reset_to_defaults(hass, entry)

    assert entry.options[CONF_CURRENCY_DISPLAY_MODE] == expected
