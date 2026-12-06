"""The coordinator's read-only state, as the lifecycle sensor and diagnostics read it."""

from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from custom_components.tibber_prices.coordinator.core import TibberPricesDataUpdateCoordinator
from custom_components.tibber_prices.diagnostics import async_get_config_entry_diagnostics

PRICE_UPDATE = datetime(2026, 3, 1, 10, 0, tzinfo=UTC)
USER_UPDATE = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)
TIMER_RUN = datetime(2026, 3, 1, 10, 4, 37, tzinfo=UTC)
TURNOVER = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)


def _coordinator() -> TibberPricesDataUpdateCoordinator:
    coordinator = object.__new__(TibberPricesDataUpdateCoordinator)
    coordinator._last_price_update = PRICE_UPDATE
    coordinator._last_user_update = USER_UPDATE
    coordinator._last_coordinator_update = TIMER_RUN
    coordinator._lifecycle_state = "fresh"
    coordinator._is_fetching = False
    coordinator._api_calls_today = 3
    coordinator._last_api_call_date = date(2026, 3, 1)
    coordinator._cached_user_data = {"viewer": {}}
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
    assert coordinator.last_coordinator_update == TIMER_RUN
    assert coordinator.lifecycle_state == "fresh"
    assert coordinator.is_fetching is False
    assert coordinator.api_calls_today == 3
    assert coordinator.last_api_call_date == date(2026, 3, 1)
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
        "last_coordinator_update",
        "lifecycle_state",
        "is_fetching",
        "api_calls_today",
        "last_api_call_date",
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
