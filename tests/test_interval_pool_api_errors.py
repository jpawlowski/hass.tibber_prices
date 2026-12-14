"""Which API errors the interval pool falls back to its cache for, and which it passes on."""

from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.tibber_prices.api.client import calculate_day_before_yesterday_midnight
from custom_components.tibber_prices.api.exceptions import (
    TibberPricesApiClientAuthenticationError,
    TibberPricesApiClientPermissionError,
)
from custom_components.tibber_prices.coordinator.interval_pool.manager import TibberPricesIntervalPool
from homeassistant.util import dt as dt_util

HOME_ID = "test_home_id"
USER_DATA: dict[str, Any] = {"viewer": {"homes": [{"id": HOME_ID, "timeZone": "Europe/Berlin"}]}}


def _pool_covering_now(error: Exception) -> tuple[TibberPricesIntervalPool, Any, Any]:
    """Return a pool whose cache covers the current hour but not the next one, and whose API raises ``error``."""
    api = MagicMock()
    api.day_before_yesterday_midnight = lambda tz: calculate_day_before_yesterday_midnight(tz, dt_util.now())
    api.async_get_price_info = AsyncMock(side_effect=error)
    api.async_get_price_info_range = AsyncMock(side_effect=error)
    pool = TibberPricesIntervalPool(home_id=HOME_ID, api=api)
    pool.set_user_data_source(lambda: USER_DATA)
    start = dt_util.now().replace(minute=0, second=0, microsecond=0)
    cached = [
        {"startsAt": (start + timedelta(minutes=15 * step)).isoformat(), "total": 0.2, "energy": 0.1, "tax": 0.1}
        for step in range(4)
    ]
    pool._add_intervals(cached, start.isoformat())  # noqa: SLF001
    return pool, start, start + timedelta(hours=2)


@pytest.mark.unit
async def test_rejected_token_is_not_answered_from_the_cache() -> None:
    """A 401 reaches the coordinator for reauth even where the cache could serve the current interval."""
    error = TibberPricesApiClientAuthenticationError("Invalid access token")
    pool, start, end = _pool_covering_now(error)

    with pytest.raises(TibberPricesApiClientAuthenticationError) as raised:
        await pool.get_intervals(start, end, track_degraded=True)

    assert raised.value is error
    assert pool.last_fetch_degraded is False


@pytest.mark.unit
async def test_forbidden_request_is_answered_from_the_cache() -> None:
    """A 403 is a passing hiccup at Tibber: the cached intervals are served and the pool marks itself degraded."""
    pool, start, end = _pool_covering_now(TibberPricesApiClientPermissionError("Forbidden"))

    intervals, api_called = await pool.get_intervals(start, end, track_degraded=True)

    assert len(intervals) == 4
    assert api_called is False
    assert pool.last_fetch_degraded is True
