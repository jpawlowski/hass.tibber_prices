"""The coordinator's read-only state, as the lifecycle sensor and diagnostics read it."""

from datetime import UTC, date, datetime, timedelta
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest

from custom_components.tibber_prices.api.client import calculate_day_before_yesterday_midnight
from custom_components.tibber_prices.coordinator.core import TibberPricesDataUpdateCoordinator
from custom_components.tibber_prices.coordinator.interval_pool import TibberPricesIntervalPool
from custom_components.tibber_prices.coordinator.lifecycle import TibberPricesLifecycle
from custom_components.tibber_prices.coordinator.price_data_manager import TibberPricesPriceDataManager
from custom_components.tibber_prices.diagnostics import async_get_config_entry_diagnostics
from custom_components.tibber_prices.utils.log_adapter import TibberPricesLogAdapter
from custom_components.tibber_prices.utils.subscription import PHASE_ACTIVE

_LOG = TibberPricesLogAdapter(logging.getLogger(__name__), "[Test]")


PRICE_UPDATE = datetime(2026, 3, 1, 10, 0, tzinfo=UTC)
USER_UPDATE = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)
TIMER_RUN = datetime(2026, 3, 1, 10, 4, 37, tzinfo=UTC)
TURNOVER = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)


def _time_mock() -> Mock:
    """Mock the time service; its midnights follow whatever now() is set to return."""
    time = Mock()
    time.get_local_midnight.side_effect = lambda offset_days=0: (
        time.now().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=offset_days)
    )
    return time


def _coordinator() -> TibberPricesDataUpdateCoordinator:
    coordinator = object.__new__(TibberPricesDataUpdateCoordinator)
    coordinator._price_data_manager = SimpleNamespace(
        last_user_update=USER_UPDATE, cached_user_data={"viewer": {}}, subscription_phase=PHASE_ACTIVE
    )
    coordinator.time = _time_mock()
    coordinator.time.now.return_value = TIMER_RUN
    coordinator.time.as_local.side_effect = lambda dt: dt
    coordinator.last_exception = None
    coordinator._lifecycle = TibberPricesLifecycle(coordinator)
    for _ in range(3):
        coordinator._lifecycle.start_fetch(PRICE_UPDATE)
        coordinator._lifecycle.end_fetch(PRICE_UPDATE, fetched=True)
    coordinator._lifecycle.record_timer_run(TIMER_RUN)
    coordinator._midnight_handler = SimpleNamespace(last_turnover_time=TURNOVER)
    coordinator._data_transformer = SimpleNamespace(has_cached_data=True)
    coordinator._period_calculator = SimpleNamespace(has_cached_periods=False)
    return coordinator


@pytest.mark.unit
def test_public_properties_mirror_internal_state() -> None:
    """Each read-only property returns the value the coordinator tracks."""
    coordinator = _coordinator()

    assert coordinator.last_successful_update == PRICE_UPDATE
    assert coordinator.last_user_update == USER_UPDATE
    assert coordinator.lifecycle.last_coordinator_update == TIMER_RUN
    assert coordinator.lifecycle.state == "fresh"
    assert coordinator.lifecycle.is_fetching is False
    assert coordinator.lifecycle.api_calls_today == 3
    assert coordinator.lifecycle.api_call_date == date(2026, 3, 1)
    assert coordinator.cached_user_data == {"viewer": {}}
    assert coordinator.last_turnover_time == TURNOVER
    assert coordinator.transformed_data_cached is True
    assert coordinator.periods_cached is False


@pytest.mark.unit
async def test_diagnostics_lifecycle_and_cache_sections_keep_their_shape() -> None:
    """Diagnostics keep the keys and values they had when they read private attributes."""
    coordinator = MagicMock()
    real = _coordinator()
    for name in (
        "last_successful_update",
        "last_user_update",
        "lifecycle",
        "cached_user_data",
        "transformed_data_cached",
        "periods_cached",
    ):
        setattr(coordinator, name, getattr(real, name))
    coordinator.data = {"priceInfo": []}
    coordinator.last_exception = None
    entry = SimpleNamespace(
        entry_id="entry1",
        version=1,
        minor_version=1,
        domain="tibber_prices",
        title="Home",
        state="loaded",
        data={},
        options={},
        runtime_data=SimpleNamespace(coordinator=coordinator, subentries={}),
    )

    result = await async_get_config_entry_diagnostics(MagicMock(), entry)  # type: ignore[arg-type] - Test stub.

    assert result["coordinator"]["update_timestamps"] == {
        "price": PRICE_UPDATE.isoformat(),
        "user": USER_UPDATE.isoformat(),
        "last_coordinator_update": TIMER_RUN.isoformat(),
    }
    assert result["coordinator"]["lifecycle"] == {
        "state": "fresh",
        "is_fetching": False,
        "api_calls_today": 3,
        "last_api_call_date": "2026-03-01",
    }
    assert result["cache_status"] == {
        "user_data_cached": True,
        "has_price_data": True,
        "transformer_cache_valid": True,
        "period_calculator_cache_valid": False,
    }


@pytest.mark.unit
async def test_refresh_user_data_updates_the_copy_the_manager_keeps() -> None:
    """A forced refresh lands in the price data manager, which every reader and the cache go through."""
    user_data = {"viewer": {"homes": [{"id": "home1"}]}}
    api = Mock()
    api.async_get_viewer_details = AsyncMock(return_value=user_data)
    time = Mock()
    time.now.return_value = USER_UPDATE
    manager = TibberPricesPriceDataManager(
        api=api,
        store=Mock(),
        log=_LOG,
        user_update_interval=timedelta(days=1),
        time=time,
        home_id="home1",
        interval_pool=Mock(),
    )
    coordinator = object.__new__(TibberPricesDataUpdateCoordinator)
    coordinator._price_data_manager = manager
    coordinator._log = _LOG
    coordinator.time = time
    coordinator._store_cache = AsyncMock()

    assert await coordinator.refresh_user_data() is True

    assert manager.cached_user_data is user_data
    assert coordinator.cached_user_data is user_data
    assert coordinator.last_user_update == USER_UPDATE
    coordinator._store_cache.assert_awaited_once()


@pytest.mark.unit
async def test_get_intervals_fetches_with_the_pools_client_and_the_managers_user_data() -> None:
    """A range request needs neither client nor user data from the caller: the pool and its owner hold both."""
    user_data = {"viewer": {"homes": [{"id": "home1", "timeZone": "UTC"}]}}
    start = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    fetched = [{"startsAt": (start + timedelta(minutes=15 * step)).isoformat(), "total": 0.2} for step in range(4)]
    api = Mock()
    api.day_before_yesterday_midnight = lambda tz: calculate_day_before_yesterday_midnight(tz, datetime.now(UTC))
    api.async_get_price_info = AsyncMock(return_value={"price_info": fetched})
    pool = TibberPricesIntervalPool(home_id="home1", api=api)
    manager = TibberPricesPriceDataManager(
        api=Mock(),
        store=Mock(),
        log=_LOG,
        user_update_interval=timedelta(days=1),
        time=Mock(),
        home_id="home1",
        interval_pool=pool,
    )
    manager._cached_user_data = user_data  # noqa: SLF001 - The manager has no setter; a refresh would need the API.
    coordinator = object.__new__(TibberPricesDataUpdateCoordinator)
    coordinator.interval_pool = pool

    intervals, api_called = await coordinator.async_get_intervals(start, start + timedelta(hours=1))

    assert api_called is True
    assert [interval["startsAt"] for interval in intervals] == [interval["startsAt"] for interval in fetched]
    api.async_get_price_info.assert_awaited_once_with("home1", user_data)
