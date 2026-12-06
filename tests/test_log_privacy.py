"""Users attach debug logs to public issues: the home's address and full ID must stay out of them."""

from datetime import datetime, timedelta
import logging
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices import _async_create_interval_pool
from custom_components.tibber_prices.const import (
    CONF_VIRTUAL_TIME_OFFSET_DAYS,
    CONF_VIRTUAL_TIME_OFFSET_HOURS,
    CONF_VIRTUAL_TIME_OFFSET_MINUTES,
    CONF_VIRTUAL_TIME_OFFSET_MODE,
    CONF_VIRTUAL_TIME_OFFSET_YEARS,
    DOMAIN,
)
from custom_components.tibber_prices.coordinator.core import TibberPricesDataUpdateCoordinator
from custom_components.tibber_prices.time_travel import MODE_DAYS, MODE_YEARLY, build_log_prefix
from homeassistant.core import HomeAssistant

HOME_ID = "96a14971-525a-4420-aae9-e5aedaa129ff"
STREET = "Musterstraße 12"
TITLE = f"{STREET}, 10115 Berlin"


def _user_data() -> dict[str, Any]:
    return {
        "viewer": {
            "userId": "user-1",
            "homes": [
                {
                    "id": HOME_ID,
                    "timeZone": "Europe/Berlin",
                    "address": {"address1": STREET, "city": "Berlin", "country": "DE"},
                    "currentSubscription": {
                        "status": "running",
                        "validFrom": "2020-01-01T00:00:00+01:00",
                        "validTo": None,
                        "priceInfo": {"current": {"currency": "EUR"}},
                    },
                }
            ],
        }
    }


async def _intervals(*, start_time: datetime, end_time: datetime, **_: Any) -> list[dict[str, Any]]:
    """Return one quarter-hourly price per interval of the requested range."""
    intervals = []
    current = start_time
    while current < end_time:
        intervals.append({"startsAt": current.isoformat(), "total": 0.25, "level": "NORMAL"})
        current += timedelta(minutes=15)
    return intervals


@pytest.mark.unit
@pytest.mark.parametrize(
    ("subentry_data", "expected"),
    [
        (None, "[home 96a1***29ff]"),
        (
            {CONF_VIRTUAL_TIME_OFFSET_MODE: MODE_DAYS, CONF_VIRTUAL_TIME_OFFSET_DAYS: 7},
            "[home 96a1***29ff view -7d]",
        ),
        (
            {
                CONF_VIRTUAL_TIME_OFFSET_MODE: MODE_YEARLY,
                CONF_VIRTUAL_TIME_OFFSET_YEARS: 1,
                CONF_VIRTUAL_TIME_OFFSET_HOURS: 2,
                CONF_VIRTUAL_TIME_OFFSET_MINUTES: 30,
            },
            "[home 96a1***29ff view -1y-2h-30m]",
        ),
    ],
)
def test_log_prefix_masks_the_home_and_names_the_view(subentry_data: dict[str, Any] | None, expected: str) -> None:
    """The prefix tells homes and views apart without their titles or the full home ID."""
    subentry = None if subentry_data is None else Mock(data=subentry_data, title=f"{TITLE} (7 days ago)")

    assert build_log_prefix(HOME_ID, subentry) == expected


@pytest.mark.integration
async def test_update_logs_neither_the_address_nor_the_full_home_id(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """A price fetch through the coordinator and its interval pool logs the masked prefix only."""
    entry = MockConfigEntry(domain=DOMAIN, title=TITLE, data={"home_id": HOME_ID, "access_token": "token"})
    entry.add_to_hass(hass)
    api = Mock(async_get_viewer_details=AsyncMock(return_value=_user_data()))
    caplog.set_level(logging.DEBUG, logger="custom_components.tibber_prices")

    with (
        patch("custom_components.tibber_prices.async_load_pool_state", AsyncMock(return_value=None)),
        patch(
            "custom_components.tibber_prices.coordinator.interval_pool.fetcher.get_price_intervals_for_range",
            side_effect=_intervals,
        ),
    ):
        pool = await _async_create_interval_pool(hass, entry, api, HOME_ID, None)
        coordinator = TibberPricesDataUpdateCoordinator(
            hass=hass, config_entry=entry, api_client=api, interval_pool=pool
        )
        try:
            data, api_called = await coordinator._price_data_manager.fetch_home_data(  # noqa: SLF001 - The fetch is the update step that logs the home; the full refresh needs the whole API mocked.
                HOME_ID, coordinator.time.now()
            )
        finally:
            await coordinator.async_shutdown()
            await pool.async_shutdown()

    assert api_called
    assert data["price_info"]
    messages = [record.getMessage() for record in caplog.records]
    assert any(message.startswith("[home 96a1***29ff] ") for message in messages)
    leaks = [message for message in messages if HOME_ID in message or STREET in message]
    assert leaks == []
