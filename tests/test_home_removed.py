"""A home that is gone from the Tibber account is noticed by the daily check, one missing for a moment is not."""

from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.const import DOMAIN
from custom_components.tibber_prices.coordinator.price_data_manager import HOME_MISSING_GRACE
from custom_components.tibber_prices.logic.subscription import PHASE_ACTIVE, PHASE_ENDED
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

pytestmark = [pytest.mark.integration, pytest.mark.freeze_time("2026-12-29T08:05:00+00:00")]


def _noticed(hass: HomeAssistant, entry: MockConfigEntry) -> bool:
    return ir.async_get(hass).async_get_issue(DOMAIN, f"home_not_found_{entry.entry_id}") is not None


async def _update_after(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory, wait: timedelta
) -> None:
    freezer.tick(wait)
    # The first update after midnight only rotates the days, so ask twice
    await entry.runtime_data.coordinator.async_refresh()
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()


@pytest.mark.parametrize("other_ids", [[], ["home-2"]], ids=["no home left", "another home left"])
async def test_a_removed_home_is_noticed_and_found_again(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    tibber_viewer: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    other_ids: list[str],
) -> None:
    """The notice comes after the grace time, survives a reload and goes within an hour of the home's return."""
    (home,) = tibber_viewer["homes"]
    tibber_viewer["homes"] = [{**home, "id": other_id} for other_id in other_ids]
    await _update_after(hass, init_integration, freezer, timedelta(hours=25))
    assert not _noticed(hass, init_integration)
    assert init_integration.runtime_data.coordinator.data["priceInfo"]

    await _update_after(hass, init_integration, freezer, HOME_MISSING_GRACE)
    assert _noticed(hass, init_integration)

    assert await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done()
    assert _noticed(hass, init_integration)

    tibber_viewer["homes"] = [home]
    await _update_after(hass, init_integration, freezer, timedelta(hours=1))
    assert not _noticed(hass, init_integration)
    assert init_integration.runtime_data.coordinator.data["priceInfo"]


async def test_a_home_missing_for_a_moment_is_kept(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    tibber_viewer: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """The time counts anew after every answer that has the home."""
    homes = tibber_viewer["homes"]
    for _ in range(2):
        tibber_viewer["homes"] = []
        await _update_after(hass, init_integration, freezer, timedelta(hours=25))
        tibber_viewer["homes"] = homes
        await _update_after(hass, init_integration, freezer, timedelta(minutes=15))

    assert not _noticed(hass, init_integration)
    assert init_integration.runtime_data.coordinator.data["priceInfo"]


async def test_an_answer_without_homes_says_nothing(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    tibber_viewer: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """An incomplete answer never counts as a removed home."""
    tibber_viewer["homes"] = None
    for _ in range(3):
        await _update_after(hass, init_integration, freezer, timedelta(hours=25))

    assert not _noticed(hass, init_integration)


async def _set_up(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_a_removed_home_misses_no_prices_for_tomorrow(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    tibber_viewer: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """In the evening there is one notice, not a second one about the prices the home cannot have."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    tibber_viewer["homes"] = []
    await _update_after(hass, init_integration, freezer, timedelta(hours=25))
    await _update_after(hass, init_integration, freezer, timedelta(hours=9))

    assert _noticed(hass, init_integration)
    assert init_integration.runtime_data.coordinator.time.now().hour >= 18
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"tomorrow_data_missing_{init_integration.entry_id}") is None


async def test_a_removed_home_does_not_start_its_subscription(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_api: AsyncMock,
    tibber_viewer: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """A home removed before its contract starts gets no price entities."""
    tibber_viewer["homes"][0]["currentSubscription"] |= {
        "status": "awaiting market",
        "validFrom": "2027-02-01T00:00:00+01:00",
        "priceInfo": {"current": None},
    }
    await _set_up(hass, config_entry)
    coordinator = config_entry.runtime_data.coordinator
    assert not coordinator.has_price_entities

    tibber_viewer["homes"] = []
    await _update_after(hass, config_entry, freezer, timedelta(hours=2))
    await _update_after(hass, config_entry, freezer, HOME_MISSING_GRACE)

    assert _noticed(hass, config_entry)
    assert config_entry.runtime_data.coordinator is coordinator
    assert not coordinator.has_price_entities


@pytest.fixture
async def ended_entry(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_api: AsyncMock,
    tibber_viewer: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> MockConfigEntry:
    """Set up a home whose contract ended two days ago, after a daily check that found nothing new."""
    tibber_viewer["homes"][0]["currentSubscription"]["validTo"] = "2026-12-27T00:00:00+01:00"
    await _set_up(hass, config_entry)
    await _update_after(hass, config_entry, freezer, timedelta(hours=25))
    assert config_entry.runtime_data.coordinator.subscription_phase == PHASE_ENDED
    return config_entry


async def test_a_home_removed_after_its_contract_ended_is_noticed(
    hass: HomeAssistant,
    ended_entry: MockConfigEntry,
    tibber_viewer: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """The clock of the entities stands still after the contract, the time without the home does not."""
    tibber_viewer["homes"] = []
    await _update_after(hass, ended_entry, freezer, timedelta(hours=25))
    assert not _noticed(hass, ended_entry)

    await _update_after(hass, ended_entry, freezer, timedelta(hours=25))
    assert _noticed(hass, ended_entry)


async def test_a_renewed_contract_is_found_by_the_daily_check(
    hass: HomeAssistant,
    ended_entry: MockConfigEntry,
    tibber_viewer: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """The daily check goes on after the contract ended."""
    tibber_viewer["homes"][0]["currentSubscription"]["validTo"] = None
    await _update_after(hass, ended_entry, freezer, timedelta(hours=25))

    assert ended_entry.runtime_data.coordinator.subscription_phase == PHASE_ACTIVE
