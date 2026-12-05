"""Setup failures that a reauthentication cannot fix stop the entry instead of asking for a new token."""

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.const import DOMAIN
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import CONF_ACCESS_TOKEN
from homeassistant.core import HomeAssistant


@pytest.mark.integration
@pytest.mark.parametrize("data", [{CONF_ACCESS_TOKEN: "token"}, {}], ids=["with_token", "without_token"])
async def test_entry_without_home_id_fails_without_reauth(hass: HomeAssistant, data: dict[str, str]) -> None:
    """An entry with no home assigned ends in a setup error, and no reauth flow starts."""
    entry = MockConfigEntry(domain=DOMAIN, title="My House", data=data)
    entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert entry.reason is not None
    assert "“My House” has no Tibber home assigned" in entry.reason
    assert not [
        flow for flow in hass.config_entries.flow.async_progress() if flow["context"]["source"] == SOURCE_REAUTH
    ]
