"""The runtime setting entities reach the calculated periods when they are restored, and stop when they are disabled."""

from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.const import (
    CONF_VIRTUAL_TIME_OFFSET_DAYS,
    CONF_VIRTUAL_TIME_OFFSET_HOURS,
    CONF_VIRTUAL_TIME_OFFSET_MINUTES,
    DOMAIN,
)
from custom_components.tibber_prices.time_travel import SUBENTRY_TYPE_TIME_TRAVEL
from homeassistant.config_entries import ConfigEntryState, ConfigSubentryDataWithId
from homeassistant.const import ATTR_ENTITY_ID, EVENT_STATE_CHANGED, STATE_UNAVAILABLE
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

VIEW = "01JTESTVIEW1"
DURATION = "best_price_period_duration"
FLEX = "best_price_flex_override"
OVERRIDES = [
    pytest.param("number", FLEX, "set_value", {"value": 33}, id="number"),
    pytest.param("switch", "best_price_enable_relaxation_override", "turn_off", {}, id="switch"),
]

pytestmark = [
    pytest.mark.usefixtures("entity_registry_enabled_by_default"),
    pytest.mark.freeze_time("2026-12-29T15:05:00+00:00"),
]


@pytest.fixture
async def entry(hass: HomeAssistant, config_entry: MockConfigEntry, mock_api: AsyncMock) -> MockConfigEntry:
    """Set up a home and a time-travel view of the day before, with the setting entities enabled."""
    view = ConfigSubentryDataWithId(
        subentry_id=VIEW,
        subentry_type=SUBENTRY_TYPE_TIME_TRAVEL,
        unique_id="view-1",
        title="Yesterday",
        data={
            CONF_VIRTUAL_TIME_OFFSET_DAYS: -1,
            CONF_VIRTUAL_TIME_OFFSET_HOURS: 0,
            CONF_VIRTUAL_TIME_OFFSET_MINUTES: 0,
        },
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=config_entry.title,
        unique_id=config_entry.unique_id,
        version=config_entry.version,
        minor_version=config_entry.minor_version,
        data=dict(config_entry.data),
        options=dict(config_entry.options),
        subentries_data=[view],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _entity_id(hass: HomeAssistant, entry: MockConfigEntry, subentry_id: str | None, key: str) -> str:
    """Return the entity of the home or its view by its key."""
    (entity_id,) = (
        entity.entity_id
        for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if entity.config_subentry_id == subentry_id and entity.unique_id.endswith(f"_{key}")
    )
    return entity_id


def _state(hass: HomeAssistant, entity_id: str) -> str:
    """Return the state of an entity that exists."""
    state = hass.states.get(entity_id)
    assert state is not None
    return state.state


@pytest.mark.integration
@pytest.mark.parametrize("subentry_id", [None, VIEW], ids=["home", "view"])
@pytest.mark.parametrize(("platform", "key", "action", "data"), OVERRIDES)
async def test_a_restored_override_counts_after_a_reload(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    subentry_id: str | None,
    platform: str,
    key: str,
    action: str,
    data: dict[str, Any],
) -> None:
    """The periods are those of the override again, from the first state of the sensor on."""
    duration = _entity_id(hass, entry, subentry_id, DURATION)
    before = _state(hass, duration)
    override = _entity_id(hass, entry, subentry_id, key)
    await hass.services.async_call(platform, action, {ATTR_ENTITY_ID: override, **data}, blocking=True)
    expected = _state(hass, duration)
    assert expected != before

    seen: list[str] = []

    @callback
    def record(event: Event[EventStateChangedData]) -> None:
        new = event.data["new_state"]
        if event.data["entity_id"] == duration and new is not None and new.state != STATE_UNAVAILABLE:
            seen.append(new.state)

    hass.bus.async_listen(EVENT_STATE_CHANGED, record)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    assert _state(hass, duration) == expected
    assert set(seen) == {expected}


@pytest.mark.integration
@pytest.mark.parametrize("subentry_id", [None, VIEW], ids=["home", "view"])
@pytest.mark.parametrize(("platform", "key", "action", "data"), OVERRIDES)
async def test_the_option_counts_again_once_the_override_is_disabled(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    subentry_id: str | None,
    platform: str,
    key: str,
    action: str,
    data: dict[str, Any],
) -> None:
    """Disabling the entity gives the setting back to the options right away."""
    duration = _entity_id(hass, entry, subentry_id, DURATION)
    before = _state(hass, duration)
    override = _entity_id(hass, entry, subentry_id, key)
    await hass.services.async_call(platform, action, {ATTR_ENTITY_ID: override, **data}, blocking=True)
    assert _state(hass, duration) != before

    er.async_get(hass).async_update_entity(override, disabled_by=er.RegistryEntryDisabler.USER)
    await hass.async_block_till_done()

    assert _state(hass, duration) == before


@pytest.fixture
def failing_update() -> Iterator[Mock]:
    """Let the calculation with the restored settings fail."""
    with patch(
        "custom_components.tibber_prices.coordinator.core.TibberPricesDataUpdateCoordinator._apply_config_overrides",
        side_effect=RuntimeError,
    ) as apply:
        yield apply


@pytest.mark.integration
async def test_a_failed_setup_leaves_no_setting_entities_behind(
    hass: HomeAssistant, entry: MockConfigEntry, request: pytest.FixtureRequest, caplog: pytest.LogCaptureFixture
) -> None:
    """The next setup finds nothing loaded and works."""
    override = _entity_id(hass, entry, None, FLEX)
    before = _state(hass, override)
    apply = request.getfixturevalue("failing_update")
    assert not await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert _state(hass, override) == STATE_UNAVAILABLE

    apply.side_effect = None
    caplog.clear()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _state(hass, override) == before
    assert [record.getMessage() for record in caplog.records if record.levelname == "ERROR"] == []
