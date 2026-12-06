"""Tests for the interval pool's debounced auto-save and its storage error handling."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.const import DOMAIN
from custom_components.tibber_prices.coordinator.interval_pool import manager as manager_module, storage
from custom_components.tibber_prices.coordinator.interval_pool.manager import TibberPricesIntervalPool
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError


def _pool(hass: HomeAssistant, entry: MockConfigEntry | None) -> TibberPricesIntervalPool:
    return TibberPricesIntervalPool(
        home_id="home",
        api=MagicMock(),
        hass=hass,
        entry_id="entry",
        config_entry=entry,
    )


async def test_save_task_belongs_to_the_config_entry(hass: HomeAssistant) -> None:
    """Unloading the entry cancels a save that is still waiting out its debounce."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    pool = _pool(hass, entry)

    pool._schedule_debounced_save()  # noqa: SLF001 - The debounced save has no public trigger or handle.
    task = pool._save_debounce_task  # noqa: SLF001 - The debounced save has no public trigger or handle.

    assert task is not None
    assert task in entry._background_tasks  # noqa: SLF001 - The debounced save has no public trigger or handle.

    await entry._async_process_on_unload(hass)  # noqa: SLF001 - The debounced save has no public trigger or handle.

    assert task.cancelled()


async def test_pool_without_entry_does_not_auto_save(hass: HomeAssistant) -> None:
    """Without a config entry to own the task, a change schedules no save."""
    pool = _pool(hass, None)

    pool._schedule_debounced_save()  # noqa: SLF001 - The debounced save has no public trigger or handle.

    assert pool._save_debounce_task is None  # noqa: SLF001 - The debounced save has no public trigger or handle.


async def test_shutdown_cancels_a_pending_save(hass: HomeAssistant) -> None:
    """Shutting the pool down cancels a save still waiting out its debounce."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    pool = _pool(hass, entry)

    pool._schedule_debounced_save()  # noqa: SLF001 - The debounced save has no public trigger or handle.
    task = pool._save_debounce_task  # noqa: SLF001 - The debounced save has no public trigger or handle.
    await pool.async_shutdown()

    assert task is not None
    assert task.cancelled()


async def test_a_new_change_restarts_the_debounce(hass: HomeAssistant) -> None:
    """A second change cancels the pending save, and only the last one writes."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    pool = _pool(hass, entry)

    with (
        patch.object(manager_module, "DEBOUNCE_DELAY_SECONDS", 0),
        patch.object(manager_module, "async_save_pool_state", AsyncMock()) as save,
    ):
        pool._schedule_debounced_save()  # noqa: SLF001 - The debounced save has no public trigger or handle.
        first = pool._save_debounce_task  # noqa: SLF001 - The debounced save has no public trigger or handle.
        pool._schedule_debounced_save()  # noqa: SLF001 - The debounced save has no public trigger or handle.
        second = pool._save_debounce_task  # noqa: SLF001 - The debounced save has no public trigger or handle.
        assert first is not None
        assert second is not None
        await asyncio.gather(first, second, return_exceptions=True)

    assert first.cancelled()
    save.assert_awaited_once()


async def test_a_failing_serialisation_is_logged_not_raised(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """Bad pool data stops the save without taking the task down with an exception."""
    pool = _pool(hass, None)

    with (
        patch.object(pool, "to_dict", side_effect=KeyError("startsAt")),
        patch.object(manager_module, "async_save_pool_state", AsyncMock()) as save,
    ):
        await pool._auto_save_pool_state()  # noqa: SLF001 - The debounced save has no public trigger or handle.

    save.assert_not_awaited()
    assert "Failed to auto-save interval pool" in caplog.text


@pytest.mark.parametrize("error", [HomeAssistantError("unsupported version"), OSError("unreadable")])
async def test_an_unreadable_store_starts_an_empty_pool(hass: HomeAssistant, error: Exception) -> None:
    """A store that cannot be read gives no pool state instead of failing the setup."""
    with patch.object(storage.Store, "async_load", AsyncMock(side_effect=error)):
        assert await storage.async_load_pool_state(hass, "entry") is None
