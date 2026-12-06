"""Creating a time-travel view, walked through Home Assistant's subentry flow interface."""

from typing import Any

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.const import (
    CONF_HEADLESS,
    CONF_REALISTIC_TOMORROW,
    CONF_TOMORROW_ARRIVAL_HOUR,
    CONF_VIRTUAL_TIME_OFFSET_DAYS,
    CONF_VIRTUAL_TIME_OFFSET_HOURS,
    CONF_VIRTUAL_TIME_OFFSET_MINUTES,
    CONF_VIRTUAL_TIME_OFFSET_MODE,
    CONF_VIRTUAL_TIME_OFFSET_YEARS,
    DEFAULT_HEADLESS,
    DEFAULT_REALISTIC_TOMORROW,
    DEFAULT_TOMORROW_ARRIVAL_HOUR,
)
from custom_components.tibber_prices.time_travel import MODE_DAYS, SUBENTRY_TYPE_TIME_TRAVEL
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

pytestmark = pytest.mark.freeze_time("2026-12-06T11:00:00+00:00")


async def _offset_form(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, Any]:
    """Start a view for the entry and pick the day offset mode."""
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_TIME_TRAVEL), context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_VIRTUAL_TIME_OFFSET_MODE: MODE_DAYS}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "offset"
    return dict(result)


@pytest.mark.integration
async def test_subentry_flow_creates_a_view_seven_days_back(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """A seven-day offset creates one view on the entry, stored as a negative offset with the default behaviour."""
    config_entry.add_to_hass(hass)
    result = await _offset_form(hass, config_entry)

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_VIRTUAL_TIME_OFFSET_DAYS: -7}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    [subentry] = config_entry.subentries.values()
    assert subentry.subentry_type == SUBENTRY_TYPE_TIME_TRAVEL
    assert subentry.unique_id == f"{config_entry.unique_id}_hist_d-7h0m0"
    assert subentry.title == "Teststraße 1, BERLIN (7 days ago)"
    assert dict(subentry.data) == {
        CONF_VIRTUAL_TIME_OFFSET_MODE: MODE_DAYS,
        CONF_VIRTUAL_TIME_OFFSET_DAYS: -7,
        CONF_VIRTUAL_TIME_OFFSET_YEARS: 0,
        CONF_VIRTUAL_TIME_OFFSET_HOURS: 0,
        CONF_VIRTUAL_TIME_OFFSET_MINUTES: 0,
        CONF_REALISTIC_TOMORROW: DEFAULT_REALISTIC_TOMORROW,
        CONF_TOMORROW_ARRIVAL_HOUR: DEFAULT_TOMORROW_ARRIVAL_HOUR,
        CONF_HEADLESS: DEFAULT_HEADLESS,
    }


@pytest.mark.integration
async def test_subentry_flow_refuses_a_view_without_offset(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """A view with no offset at all would mirror the live home, so the form asks for one."""
    config_entry.add_to_hass(hass)
    result = await _offset_form(hass, config_entry)

    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {CONF_VIRTUAL_TIME_OFFSET_DAYS: 0})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "no_time_offset"}
    assert config_entry.subentries == {}


@pytest.mark.integration
async def test_subentry_flow_aborts_on_a_duplicate_view(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """A second view with the same offset aborts instead of creating a twin."""
    config_entry.add_to_hass(hass)
    first = await _offset_form(hass, config_entry)
    await hass.config_entries.subentries.async_configure(first["flow_id"], {CONF_VIRTUAL_TIME_OFFSET_DAYS: -7})
    second = await _offset_form(hass, config_entry)

    result = await hass.config_entries.subentries.async_configure(
        second["flow_id"], {CONF_VIRTUAL_TIME_OFFSET_DAYS: -7}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert len(config_entry.subentries) == 1
