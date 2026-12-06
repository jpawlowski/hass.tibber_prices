"""Users attach debug logs to public issues: the home's address and full ID must stay out of them."""

import logging
from typing import Any
from unittest.mock import Mock

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.const import (
    CONF_VIRTUAL_TIME_OFFSET_DAYS,
    CONF_VIRTUAL_TIME_OFFSET_HOURS,
    CONF_VIRTUAL_TIME_OFFSET_MINUTES,
    CONF_VIRTUAL_TIME_OFFSET_MODE,
    CONF_VIRTUAL_TIME_OFFSET_YEARS,
)
from custom_components.tibber_prices.time_travel import MODE_DAYS, MODE_YEARLY, build_log_prefix
from custom_components.tibber_prices.utils.log_adapter import TibberPricesLogAdapter
from homeassistant.core import HomeAssistant

HOME_ID = "96a14971-525a-4420-aae9-e5aedaa129ff"
TITLE = "Musterstraße 12, 10115 Berlin"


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


@pytest.mark.unit
def test_log_adapter_prefixes_lines_of_each_modules_own_logger(caplog: pytest.LogCaptureFixture) -> None:
    """A component logs through its own module logger, formats lazily and reports its own call site."""
    caplog.set_level(logging.DEBUG)
    coordinator_log = TibberPricesLogAdapter(logging.getLogger("tibber_test.core"), build_log_prefix(HOME_ID, None))

    coordinator_log.for_logger(logging.getLogger("tibber_test.component")).debug("Fetched %d intervals", 96)

    (record,) = caplog.records
    assert record.name == "tibber_test.component"
    assert record.getMessage() == "[home 96a1***29ff] Fetched 96 intervals"
    assert record.funcName == "test_log_adapter_prefixes_lines_of_each_modules_own_logger"


@pytest.mark.integration
@pytest.mark.usefixtures("mock_api")
async def test_setup_logs_neither_the_address_nor_the_full_home_id(
    hass: HomeAssistant, config_entry: MockConfigEntry, caplog: pytest.LogCaptureFixture
) -> None:
    """Setting up a home and fetching its prices logs neither its street nor its home ID."""
    caplog.set_level(logging.DEBUG, logger="custom_components.tibber_prices")
    config_entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()

    messages = [
        record.getMessage() for record in caplog.records if record.name.startswith("custom_components.tibber_prices")
    ]
    assert messages
    home_id = config_entry.data["home_id"]
    street = config_entry.data["home_data"]["address"]["address1"]
    leaks = [message for message in messages if home_id in message or street in message]
    assert leaks == []
    assert any(message.startswith(build_log_prefix(home_id, None)) for message in messages)
