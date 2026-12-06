"""
Cache management for coordinator persistent storage.

This module handles persistent storage for the coordinator, storing:
- user_data: Account/home metadata (required, refreshed daily)
- Timestamps for cache validation and lifecycle tracking

**Storage Architecture (as of v0.25.0):**

There are TWO persistent storage files per config entry:

1. `tibber_prices.{entry_id}` (this module)
   - user_data: Account info, home metadata, timezone, currency
   - Timestamps: last_user_update, last_midnight_check

2. `tibber_prices.interval_pool.{entry_id}` (coordinator/interval_pool/storage.py)
   - Intervals: Deduplicated quarter-hourly price data (source of truth)
   - Fetch metadata: When each interval was fetched
   - Protected range: Which intervals to keep during cleanup

**Single Source of Truth:**
Price intervals are ONLY stored in IntervalPool. This cache stores only
user metadata and timestamps. The IntervalPool handles all price data
fetching, caching, and persistence independently.
"""

import logging
from typing import TYPE_CHECKING, Any, NamedTuple

if TYPE_CHECKING:
    from datetime import datetime

    from custom_components.tibber_prices.utils.log_adapter import TibberPricesLogAdapter
    from homeassistant.helpers.storage import Store

    from .time_service import TibberPricesTimeService

_LOGGER = logging.getLogger(__name__)


class TibberPricesCacheData(NamedTuple):
    """Cache data structure for user metadata (price data is in IntervalPool)."""

    user_data: dict[str, Any] | None
    last_user_update: datetime | None
    last_midnight_check: datetime | None


async def load_cache(
    store: Store,
    log: TibberPricesLogAdapter,
    *,
    time: TibberPricesTimeService,
) -> TibberPricesCacheData:
    """Load cached user data from storage (price data is in IntervalPool)."""
    log = log.for_logger(_LOGGER)
    try:
        stored = await store.async_load()
        if stored:
            cached_user_data = stored.get("user_data")

            # Restore timestamps
            last_user_update = None
            last_midnight_check = None

            if last_user_update_str := stored.get("last_user_update"):
                last_user_update = time.parse_datetime(last_user_update_str)
            if last_midnight_check_str := stored.get("last_midnight_check"):
                last_midnight_check = time.parse_datetime(last_midnight_check_str)

            log.debug("Cache loaded successfully")
            return TibberPricesCacheData(
                user_data=cached_user_data,
                last_user_update=last_user_update,
                last_midnight_check=last_midnight_check,
            )

        log.debug("No cache found, will fetch fresh data")
    except OSError as ex:
        log.warning("Failed to load cache: %s", ex)

    return TibberPricesCacheData(
        user_data=None,
        last_user_update=None,
        last_midnight_check=None,
    )


async def save_cache(
    store: Store,
    cache_data: TibberPricesCacheData,
    log: TibberPricesLogAdapter,
) -> None:
    """Store cache data (user metadata only, price data is in IntervalPool)."""
    log = log.for_logger(_LOGGER)
    data = {
        "user_data": cache_data.user_data,
        "last_user_update": (cache_data.last_user_update.isoformat() if cache_data.last_user_update else None),
        "last_midnight_check": (cache_data.last_midnight_check.isoformat() if cache_data.last_midnight_check else None),
    }

    try:
        await store.async_save(data)
        log.debug("Cache stored successfully")
    except OSError:
        log.exception("Failed to store cache")
