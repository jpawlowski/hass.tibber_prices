"""The refresh_user_data action, called through Home Assistant's service interface."""

from unittest.mock import AsyncMock

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.api import (
    TibberPricesApiClientAuthenticationError,
    TibberPricesApiClientCommunicationError,
)
from custom_components.tibber_prices.const import DOMAIN
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError


def _reauth_flows(hass: HomeAssistant) -> list[str]:
    """Return the entry IDs of the reauth flows in progress for this integration."""
    return [
        flow["context"]["entry_id"]
        for flow in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
        if flow["context"]["source"] == SOURCE_REAUTH
    ]


@pytest.mark.integration
async def test_rejected_token_fails_the_action_and_starts_reauth(
    hass: HomeAssistant, init_integration: MockConfigEntry, mock_api: AsyncMock
) -> None:
    """A token Tibber rejects ends the action with an error and asks the user for a new one."""
    mock_api.side_effect = TibberPricesApiClientAuthenticationError("Invalid access token")

    with pytest.raises(HomeAssistantError) as raised:
        await hass.services.async_call(
            DOMAIN,
            "refresh_user_data",
            {"entry_id": init_integration.entry_id},
            blocking=True,
            return_response=True,
        )
    await hass.async_block_till_done()

    assert raised.value.translation_key == "invalid_access_token"
    assert _reauth_flows(hass) == [init_integration.entry_id]


@pytest.mark.integration
async def test_unreachable_api_answers_without_starting_reauth(
    hass: HomeAssistant, init_integration: MockConfigEntry, mock_api: AsyncMock
) -> None:
    """A passing failure answers with success False and leaves the token alone."""
    mock_api.side_effect = TibberPricesApiClientCommunicationError("Connection failed")

    response = await hass.services.async_call(
        DOMAIN,
        "refresh_user_data",
        {"entry_id": init_integration.entry_id},
        blocking=True,
        return_response=True,
    )
    await hass.async_block_till_done()

    assert response is not None
    assert response["success"] is False
    assert _reauth_flows(hass) == []
