"""Setting up and unloading a config entry through Home Assistant's config entry interface."""

from collections.abc import Awaitable, Callable
from typing import Any
from unittest.mock import AsyncMock

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.api import (
    TibberPricesApiClient,
    TibberPricesApiClientAuthenticationError,
    TibberPricesApiClientCommunicationError,
)
from custom_components.tibber_prices.api.queries import TibberPricesQueryType
from custom_components.tibber_prices.const import DOMAIN
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

CURRENT_PRICE = "sensor.teststrasse_1_berlin_current_electricity_price"
CONNECTION = "binary_sensor.teststrasse_1_berlin_tibber_api_connection"
CHART_METADATA = "sensor.teststrasse_1_berlin_chart_metadata"


def _flows(hass: HomeAssistant) -> list[tuple[str, str]]:
    """Return source and entry ID of every flow in progress for this integration."""
    return [
        (flow["context"]["source"], flow["context"]["entry_id"])
        for flow in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    ]


def _reject_price_queries(answer: Callable[..., Awaitable[dict[str, Any]]]) -> Callable[..., Awaitable[dict[str, Any]]]:
    """Keep answering the account query, but reject the token as soon as prices are asked for."""

    async def reject(
        client: TibberPricesApiClient,
        data: dict | None = None,
        headers: dict | None = None,
        query_type: TibberPricesQueryType = TibberPricesQueryType.USER,
    ) -> dict[str, Any]:
        if query_type is TibberPricesQueryType.USER:
            return await answer(client, data, headers, query_type)
        msg = "Invalid access token"
        raise TibberPricesApiClientAuthenticationError(msg)

    return reject


@pytest.mark.integration
@pytest.mark.freeze_time("2026-12-06T11:00:00+00:00")
async def test_setup_creates_the_home_device_and_its_entities(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """A valid token and price data load the entry, register the home and give its entities a state."""
    assert init_integration.state is ConfigEntryState.LOADED

    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, init_integration.unique_id), init_integration.entry_id
    )
    assert device is not None
    assert device.config_entry_id == init_integration.entry_id

    enabled = [
        entry.entity_id
        for entry in er.async_entries_for_config_entry(entity_registry, init_integration.entry_id)
        if not entry.disabled
    ]
    assert enabled
    assert [entity_id for entity_id in enabled if hass.states.get(entity_id) is None] == []

    # 12:00 in Berlin is interval 48 of the day: 0.20 + 0.10 * 48 / 96 = 0.25 EUR, shown in ct.
    price = hass.states.get(CURRENT_PRICE)
    assert price is not None
    assert price.state == "25.0"
    connection = hass.states.get(CONNECTION)
    assert connection is not None
    assert connection.state == STATE_ON


@pytest.mark.integration
@pytest.mark.xfail(
    strict=True,
    reason=(
        "Bug: the chart metadata sensor calls tibber_prices.get_chartdata while the entry is still being set up; "
        "the action refuses an entry that is not loaded yet, so the sensor starts in 'error' and logs a traceback"
    ),
)
async def test_chart_metadata_is_ready_after_setup(
    hass: HomeAssistant, init_integration: MockConfigEntry, caplog: pytest.LogCaptureFixture
) -> None:
    """The chart metadata sensor has its metadata right after the entry loaded, without an error in the log."""
    assert init_integration.state is ConfigEntryState.LOADED

    state = hass.states.get(CHART_METADATA)
    assert state is not None
    assert state.state == "ready"
    assert "Chart metadata service call failed" not in caplog.text


@pytest.mark.integration
async def test_unload_returns_the_entry_to_not_loaded(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Unloading a loaded entry succeeds, leaves it not loaded and its entities unavailable."""
    assert await hass.config_entries.async_unload(init_integration.entry_id)
    await hass.async_block_till_done()

    assert init_integration.state is ConfigEntryState.NOT_LOADED
    price = hass.states.get(CURRENT_PRICE)
    assert price is not None
    assert price.state == STATE_UNAVAILABLE


@pytest.mark.integration
async def test_token_rejected_for_prices_stops_setup_and_starts_reauth(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_api: AsyncMock
) -> None:
    """A token Tibber rejects when prices are fetched ends in a setup error and asks the user for a new one."""
    mock_api.side_effect = _reject_price_queries(mock_api.side_effect)
    config_entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    assert _flows(hass) == [(SOURCE_REAUTH, config_entry.entry_id)]


@pytest.mark.integration
@pytest.mark.xfail(
    strict=True,
    reason=(
        "Bug: PriceDataManager._ensure_user_data() re-raises every API error as a plain TibberPricesApiClientError, "
        "so a token rejected on the first (account) query becomes UpdateFailed and the entry retries for ever "
        "instead of starting reauthentication"
    ),
)
async def test_token_rejected_for_account_stops_setup_and_starts_reauth(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_api: AsyncMock
) -> None:
    """A token Tibber rejects on the very first query ends in a setup error and asks the user for a new one."""
    mock_api.side_effect = TibberPricesApiClientAuthenticationError("Invalid access token")
    config_entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    assert _flows(hass) == [(SOURCE_REAUTH, config_entry.entry_id)]


@pytest.mark.integration
async def test_unreachable_api_retries_setup(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_api: AsyncMock
) -> None:
    """An unreachable API leaves the entry waiting to retry, without asking for a new token."""
    mock_api.side_effect = TibberPricesApiClientCommunicationError("Connection failed")
    config_entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert _flows(hass) == []
