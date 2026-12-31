"""Interval pool manager - main coordinator for interval caching."""

import asyncio
from collections.abc import Callable
import contextlib
from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from custom_components.tibber_prices.api.client import extract_home_timezones
from custom_components.tibber_prices.api.exceptions import (
    TibberPricesApiClientError,
    TibberPricesApiClientTransientError,
    TibberPricesApiClientUnreachableError,
)
from custom_components.tibber_prices.logic.time import as_utc
from custom_components.tibber_prices.time_travel import build_log_prefix
from custom_components.tibber_prices.utils.log_adapter import TibberPricesLogAdapter
from homeassistant.util import dt as dt_util

from .cache import TibberPricesIntervalPoolFetchGroupCache
from .fetcher import TibberPricesIntervalPoolFetcher
from .garbage_collector import MAX_CACHE_SIZE, TibberPricesIntervalPoolGarbageCollector
from .index import TibberPricesIntervalPoolTimestampIndex
from .storage import async_save_pool_state

if TYPE_CHECKING:
    from custom_components.tibber_prices.api.client import TibberPricesApiClient
    from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
    from homeassistant.config_entries import ConfigEntry

_LOGGER = logging.getLogger(__name__)
_LOGGER_DETAILS = logging.getLogger(__name__ + ".details")

# Longest interval length in minutes, used as the upper bound when deriving an
# interval's length from the gap to its successor.
INTERVAL_HOURLY = 60

# Debounce delay for auto-save (seconds)
DEBOUNCE_DELAY_SECONDS = 3.0

# The day-ahead auction closes at noon, so before that nobody can have prices for tomorrow.
# An hour earlier than the sensors ask, so that a service action gets prices that come early.
TOMORROW_PUBLISHABLE_HOUR = 12

# How long an answer without tomorrow's prices counts for service actions
TOMORROW_RETRY_INTERVAL = timedelta(minutes=5)

# Maximum UTC difference (seconds) between two intervals that share the same naive
# local timestamp to still be considered a true duplicate (not a DST fall-back pair).
# True duplicates differ by 0 s; DST fall-back pairs differ by ~3600 s.
_DST_COLLISION_MAX_SAME_UTC_S = 60


def _normalize_starts_at(starts_at: datetime | str) -> str:
    """Normalize startsAt to consistent format (YYYY-MM-DDTHH:MM:SS)."""
    if isinstance(starts_at, datetime):
        return starts_at.strftime("%Y-%m-%dT%H:%M:%S")
    return starts_at[:19]


def _merge_intervals(
    cached: list[dict[str, Any]], fetched: list[dict[str, Any]], start_time: datetime, end_time: datetime
) -> list[dict[str, Any]]:
    """
    Return the intervals of both that start in [start_time, end_time), each moment once and in order.

    The cached interval wins over a fetched one of the same moment, as in the cache itself (_touch_intervals).
    The next call returns the same price as long as garbage collection has not evicted the interval.
    """
    by_moment = {datetime.fromisoformat(interval["startsAt"]): dict(interval) for interval in fetched}
    by_moment.update({datetime.fromisoformat(interval["startsAt"]): interval for interval in cached})
    return [by_moment[moment] for moment in sorted(by_moment) if start_time <= moment < end_time]


def _is_same_instant(first: datetime, second: datetime) -> bool:
    """Return True if two aware datetimes are the same moment, within the re-fetch tolerance."""
    return abs((first - second).total_seconds()) <= _DST_COLLISION_MAX_SAME_UTC_S


def _clean_dst_extras(extras: list[Any], primary_start: datetime | None) -> list[dict[str, Any]]:
    """
    Clean the extras of one key of a stored pool.

    Drops entries that cannot be read, that repeat the indexed interval, or that repeat an
    earlier extra. A repeat replaces the earlier entry, so the most recently stored copy wins
    - the same rule the runtime applies when an extra is fetched again.
    """
    result: list[dict[str, Any]] = []
    starts: list[datetime] = []
    for extra in extras:
        try:
            start = datetime.fromisoformat(extra["startsAt"])
        except KeyError, TypeError, ValueError:
            continue
        if primary_start is not None and _is_same_instant(start, primary_start):
            continue
        for position, known in enumerate(starts):
            if _is_same_instant(start, known):
                result[position] = extra
                break
        else:
            starts.append(start)
            result.append(extra)
    return result


class TibberPricesIntervalPool:
    """
    High-performance interval cache manager for a single Tibber home.

    Coordinates all interval pool components:
    - TibberPricesIntervalPoolFetchGroupCache: Stores fetch groups and manages protected ranges
    - TibberPricesIntervalPoolTimestampIndex: Provides O(1) timestamp lookups
    - TibberPricesIntervalPoolGarbageCollector: Evicts old fetch groups when cache exceeds limits
    - TibberPricesIntervalPoolFetcher: Detects gaps and fetches missing intervals from API

    Architecture:
    - Each manager handles exactly ONE home (1:1 with config entry)
    - home_id is immutable after initialization
    - All operations are thread-safe via asyncio locks

    Features:
    - Fetch-time based eviction (oldest fetch groups removed first)
    - Protected date range (day-before-yesterday to tomorrow never evicted)
    - Fast O(1) lookups by timestamp
    - Automatic gap detection and API fetching
    - Debounced auto-save to prevent excessive I/O

    Example:
        manager = TibberPricesIntervalPool(home_id="abc123", hass=hass, entry_id=entry.entry_id, config_entry=entry)
        manager.set_user_data_source(lambda: user_data)
        intervals = await manager.get_intervals(
            start_time=datetime(...),
            end_time=datetime(...),
            track_degraded=True,
        )

    """

    def __init__(
        self,
        *,
        home_id: str,
        api: TibberPricesApiClient,
        hass: Any | None = None,
        entry_id: str | None = None,
        config_entry: ConfigEntry | None = None,
        time_service: TibberPricesTimeService | None = None,
        log: TibberPricesLogAdapter | None = None,
    ) -> None:
        """
        Initialize interval pool manager.

        Args:
            home_id: Tibber home ID (required, immutable).
            api: API client for fetching intervals.
            hass: HomeAssistant instance for auto-save (optional).
            entry_id: Storage ID for auto-save (optional).
            config_entry: Config entry that owns the auto-save task, so unloading it cancels the task. Auto-save
                needs all three of hass, entry_id and config_entry; without them the pool is never saved on change.
            time_service: TimeService for time-travel support (optional).
                         If None, uses real time (dt_util.now()).
            log: Logger carrying the prefix of the home and view; one with the masked home ID if None.

        """
        self._home_id = home_id
        log = log or TibberPricesLogAdapter(_LOGGER, build_log_prefix(home_id, None))
        self._log = log.for_logger(_LOGGER)
        self._log_details = log.for_logger(_LOGGER_DETAILS)
        self._time_service = time_service

        # Initialize components with dependency injection
        self._cache = TibberPricesIntervalPoolFetchGroupCache(time_service=time_service)
        self._index = TibberPricesIntervalPoolTimestampIndex()
        self._gc = TibberPricesIntervalPoolGarbageCollector(self._cache, self._index, log)
        self._fetcher = TibberPricesIntervalPoolFetcher(api, self._cache, self._index, home_id, log=log)

        # Auto-save support
        self._hass = hass
        self._entry_id = entry_id
        self._config_entry = config_entry
        self._save_debounce_task: asyncio.Task | None = None
        self._save_lock = asyncio.Lock()

        # Degraded-mode tracking (cache fallback during API outage).
        # When a fetch fails but cached data still covers the current interval,
        # the pool keeps serving cached data and flags itself as degraded so the
        # coordinator can expose this on the connection sensor. Reset on success.
        self._last_fetch_degraded = False
        self._last_fetch_error: str | None = None

        # When Tibber last answered a request that reached past today
        self._asked_past_today: datetime | None = None

        # DST fall-back extra intervals.
        # On DST fall-back nights (e.g. last Sunday October in EU), wall-clock
        # 02:00-02:45 occurs twice: once in CEST (+02:00) and once in CET (+01:00).
        # The main index uses naive 19-char keys, so the second batch collides.
        # To avoid discarding the CET hour's price data, we store the colliding
        # entries here keyed by their normalized timestamp.
        # Structure: {"2026-10-25T02:00:00": [{"startsAt": "...+01:00", ...}], ...}
        self._dst_extras: dict[str, list[dict[str, Any]]] = {}

        self._user_data: Callable[[], dict[str, Any] | None] = lambda: None

        # The home's time zone (its name), kept with the pool: after a restart the protected
        # range counts the home's days before the first fetch already
        self._home_timezone: str | None = None

    def set_user_data_source(self, user_data: Callable[[], dict[str, Any] | None]) -> None:
        """
        Read the account's user data, which carries the home's time zone, from ``user_data``.

        The pool is created or restored before the price data manager that holds the user
        data, so the manager binds itself here once it exists.
        """
        self._user_data = user_data

    def set_home_timezone(self, name: str | None) -> None:
        """Count the protected days in the home's time zone (None: Home Assistant's)."""
        self._home_timezone = name
        self._cache.set_home_timezone(ZoneInfo(name) if name else None)

    def set_time_service(self, time_service: TibberPricesTimeService | None) -> None:
        """
        Replace the TimeService this pool works against.

        The coordinator hands in a fresh instance each update cycle. A time-travel
        coordinator's instance is offset into the past, which shifts both the fetch
        window in get_sensor_data() and the GC-protected range in the fetch group
        cache - without this the pool would keep protecting the live 4-day window
        and garbage-collect the historical data it just fetched.

        Args:
            time_service: TimeService to use, or None to fall back to real time.

        """
        self._time_service = time_service
        self._cache.set_time_service(time_service)

    @property
    def last_fetch_degraded(self) -> bool:
        """Return True if the most recent API fetch fell back to cached data."""
        return self._last_fetch_degraded

    @property
    def last_fetch_error(self) -> str | None:
        """Return the error message of the most recent degraded fetch, if any."""
        return self._last_fetch_error

    async def get_intervals(
        self,
        start_time: datetime,
        end_time: datetime,
        *,
        track_degraded: bool,
    ) -> tuple[list[dict[str, Any]], bool]:
        """
        Get price intervals for time range (cached + fetch missing).

        Main entry point for retrieving intervals. Coordinates:
        1. Check cache for existing intervals
        2. Detect missing time ranges
        3. Fetch missing ranges from API
        4. Add new intervals to cache (may trigger GC)
        5. Return what was cached before the request together with what was fetched

        The result is never read back from the cache after fetching: the cache holds at most
        MAX_CACHE_SIZE intervals and evicts the rest, also those just asked for.

        Args:
            start_time: Start of range (inclusive, timezone-aware).
            end_time: End of range (exclusive, timezone-aware).
            track_degraded: When True, API failures update the pool's
                degraded-state flags (last_fetch_degraded/last_fetch_error) which
                govern sensor availability, and the cache-fallback path is used to
                keep sensors alive. This is the SENSOR path (get_sensor_data).
                When False, the call is a SERVICE request: it must never touch
                sensor-health state. Any API error is propagated unchanged so the
                service handler can return a structured "data unavailable" response
                without impairing sensors.

        Returns:
            Tuple of (intervals, api_called):
            - intervals: List of price interval dicts in chronological order.
                        Contains ALL intervals in requested range (cached + fetched) that
                        Tibber has. Exception: with track_degraded=True, a failed fetch returns
                        what is available as long as it covers the current interval. With
                        track_degraded=False, prices for tomorrow may be up to
                        TOMORROW_RETRY_INTERVAL late (_publishable).
            - api_called: True if API was called to fetch missing data, False if there was nothing
                        to ask for or if the fetch failed.

        Raises:
            TibberPricesApiClientError: If API calls fail or validation errors.

        """
        # Validate inputs
        user_data = self._user_data()
        if not user_data:
            msg = "User data required for timezone-aware price fetching"
            raise TibberPricesApiClientTransientError(msg)

        # In UTC: times in one zone compare by wall clock, which runs twice through the repeated hour
        if as_utc(start_time) >= as_utc(end_time):
            msg = f"Invalid time range: start_time ({start_time}) must be before end_time ({end_time})"
            raise TibberPricesApiClientError(msg)

        # Convert to ISO strings for cache operations
        start_time_iso = start_time.isoformat()
        end_time_iso = end_time.isoformat()

        self._log_details.debug(
            "Interval pool request: range %s to %s",
            start_time_iso,
            end_time_iso,
        )

        # Get cached intervals using index
        # The index knows wall-clock times only, so a bound in the repeated hour would cut off intervals:
        # read an hour more on both sides. Coverage check and result compare real time.
        cached_intervals = self._get_cached_intervals(
            (start_time - timedelta(hours=1)).isoformat(), (end_time + timedelta(hours=1)).isoformat()
        )

        # Check coverage - find ranges not in cache
        missing_ranges = self._fetcher.check_coverage(cached_intervals, start_time_iso, end_time_iso)
        if not track_degraded:
            missing_ranges = self._publishable(missing_ranges)

        if missing_ranges:
            self._log_details.debug(
                "Coverage check: %d range(s) missing - will fetch from API",
                len(missing_ranges),
            )
        else:
            self._log_details.debug(
                "Coverage check: nothing missing that Tibber can have - no API calls needed",
            )

        # Fetch missing ranges from API
        api_fetch_failed = False
        fetched: list[dict[str, Any]] = []
        if missing_ranges:
            fetch_time_iso = dt_util.now().isoformat()

            def _keep(intervals: list[dict[str, Any]], _: str) -> None:
                fetched.extend(intervals)
                self._add_intervals(intervals, fetch_time_iso)

            try:
                await self._fetcher.fetch_missing_ranges(
                    user_data=user_data,
                    missing_ranges=missing_ranges,
                    on_intervals_fetched=_keep,
                )
            except TibberPricesApiClientTransientError as err:
                if not track_degraded:
                    # Service request: never mutate sensor-health degraded state and never
                    # silently serve a partial cache. Propagate so the service handler can
                    # return a structured "data unavailable" response. Sensor availability
                    # is governed solely by the regular coordinator update (get_sensor_data).
                    raise
                #
                # Resilience strategy: As long as the cache still covers the CURRENT
                # interval, keep serving locally cached data so the integration keeps
                # working benevolently through temporary outages. The next regular update
                # cycle will retry the API automatically.
                #
                # Ranges fetched before the failure count as well.
                available_intervals = _merge_intervals(cached_intervals, fetched, start_time, end_time)
                if self._covers_current_interval(available_intervals):
                    self._log.log(
                        logging.INFO if isinstance(err, TibberPricesApiClientUnreachableError) else logging.WARNING,
                        "Tibber API temporarily unavailable (%s) - continuing with "
                        "%d cached intervals that still cover the current interval. "
                        "Will retry on next update cycle",
                        err,
                        len(available_intervals),
                    )
                    api_fetch_failed = True
                    # Flag degraded mode so the coordinator/connection sensor can surface it.
                    self._last_fetch_degraded = True
                    self._last_fetch_error = str(err)
                else:
                    # No cached data for the current interval - we cannot serve valid
                    # prices. Re-raise so the caller can mark the entry as not-ready
                    # (fresh setup) or raise UpdateFailed (running integration).
                    self._log.debug(
                        "Tibber API unavailable (%s) and no cached data covers the "
                        "current interval - cannot provide price data",
                        err,
                    )
                    raise
            else:
                self._note_asked(missing_ranges)
                # Fetch succeeded - clear any previous degraded state (sensor path only).
                # Service requests (track_degraded=False) must not clear a real sensor
                # degradation, otherwise a successful service fetch could mask it.
                if track_degraded:
                    self._last_fetch_degraded = False
                    self._last_fetch_error = None

        final_result = _merge_intervals(cached_intervals, fetched, start_time, end_time)
        if missing_ranges and not track_degraded:
            self._log_holes(final_result, start_time, end_time)

        # Track if API was called (True if any missing ranges were attempted)
        # If fetch failed but we fell back to cache, treat as "no API call succeeded"
        api_called = len(missing_ranges) > 0 and not api_fetch_failed

        self._log_details.debug(
            "Pool returning %d intervals (from cache: %d, fetched from API: %d ranges, api_called=%s)",
            len(final_result),
            len(cached_intervals),
            len(missing_ranges),
            api_called,
        )

        return final_result, api_called

    def _end_of_today(self) -> datetime:
        """Return the end of the home's day in real time, which Tibber's prices follow in a time-travel view too."""
        user_data = self._user_data()
        name = extract_home_timezones(user_data).get(self._home_id) if user_data else None
        now = dt_util.now(ZoneInfo(name)) if name else dt_util.now()
        return (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)

    def _publishable(self, ranges: list[tuple[str, str]]) -> list[tuple[str, str]]:
        """
        Return the part of missing ranges that Tibber can have prices for, for a service action.

        A search may reach days ahead, and asking for them at every call brings nothing. Tomorrow is left out as well
        while an answer without it is fresh.
        """
        limit = self._end_of_today()
        now = dt_util.now(limit.tzinfo)
        asked = self._asked_past_today
        if now.hour >= TOMORROW_PUBLISHABLE_HOUR and (asked is None or now - asked >= TOMORROW_RETRY_INTERVAL):
            limit += timedelta(days=1)
        limit_utc = as_utc(limit)
        return [
            (start, end if as_utc(datetime.fromisoformat(end)) <= limit_utc else limit.isoformat())
            for start, end in ranges
            if as_utc(datetime.fromisoformat(start)) < limit_utc
        ]

    def _note_asked(self, ranges: list[tuple[str, str]]) -> None:
        """Remember that Tibber just answered, if the request reached past today."""
        end_of_today = as_utc(self._end_of_today())
        if any(as_utc(datetime.fromisoformat(end)) > end_of_today for _, end in ranges):
            self._asked_past_today = dt_util.now()

    def _log_holes(self, intervals: list[dict[str, Any]], start_time: datetime, end_time: datetime) -> None:
        """
        Warn about prices missing from the answer to a service action, which reports success with what exists.

        Prices before the first one, from before the contract began, and prices that are still to come are not
        reported.
        """
        if not intervals:
            return
        first = datetime.fromisoformat(intervals[0]["startsAt"])
        known_until = min(as_utc(end_time), as_utc(dt_util.now()))
        if as_utc(first) >= known_until:
            return
        holes = self._fetcher.check_coverage(intervals, first.isoformat(), known_until.isoformat())
        if holes:
            self._log.warning(
                "Tibber has no prices for %d part(s) of the requested range %s to %s, the first from %s to %s",
                len(holes),
                start_time.isoformat(),
                end_time.isoformat(),
                *holes[0],
            )

    def _sensor_window(self) -> tuple[datetime, datetime, datetime]:
        """
        Return the 4-day sensor window in the home's timezone.

        Returns:
            Tuple of (day-before-yesterday 00:00, end of today, end of tomorrow).

        """
        user_data = self._user_data()
        tz_str = extract_home_timezones(user_data).get(self._home_id) if user_data else None

        # Calculate range in home's timezone
        tz = ZoneInfo(tz_str) if tz_str else None
        # Protected from GC: the same days as fetched here, counted in the home's time zone
        self.set_home_timezone(tz_str)
        now = self._time_service.now() if self._time_service else dt_util.now()
        now_local = now.astimezone(tz) if tz else now

        # Day before yesterday 00:00 (start) - same for both fetch and return
        day_before_yesterday = (now_local - timedelta(days=2)).replace(hour=0, minute=0, second=0, microsecond=0)
        end_of_today = (now_local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        end_of_tomorrow = (now_local + timedelta(days=2)).replace(hour=0, minute=0, second=0, microsecond=0)
        return day_before_yesterday, end_of_today, end_of_tomorrow

    def get_cached_sensor_data(self) -> list[dict[str, Any]]:
        """
        Return the 4-day sensor window from the cache alone, never calling the API.

        For a subscription that ended: Tibber has nothing more to add, so asking
        for what the cache lacks would only produce a failing request every cycle.
        """
        day_before_yesterday, _, end_of_tomorrow = self._sensor_window()
        return self._get_cached_intervals(day_before_yesterday.isoformat(), end_of_tomorrow.isoformat())

    async def get_sensor_data(
        self,
        *,
        include_tomorrow: bool = True,
    ) -> tuple[list[dict[str, Any]], bool]:
        """
        Get price intervals for sensor data (day-before-yesterday to end-of-tomorrow).

        Convenience method for coordinator/sensors that need the standard 4-day window:
        - Day before yesterday (for trailing 24h averages at midnight)
        - Yesterday (for trailing 24h averages)
        - Today (current prices)
        - Tomorrow (if available in cache)

        IMPORTANT - Two distinct behaviors:
        1. API FETCH: Controlled by include_tomorrow flag
           - include_tomorrow=False → Only fetch up to end of today (prevents API spam before 13:00)
           - include_tomorrow=True → Fetch including tomorrow data
        2. RETURN DATA: Always returns full protected range (including tomorrow if cached)
           - This ensures cached tomorrow data is used even if include_tomorrow=False

        The separation prevents the following bug:
        - If include_tomorrow affected both fetch AND return, cached tomorrow data
          would be lost when include_tomorrow=False, causing infinite refresh loops.

        Args:
            include_tomorrow: If True, fetch tomorrow's data from API. If False,
                             only fetch up to end of today. Default True.
                             DOES NOT affect returned data - always returns full range.

        Returns:
            Tuple of (intervals, api_called):
            - intervals: List of price interval dicts for the 4-day window (including any cached
                        tomorrow data), sorted by startsAt.
            - api_called: True if API was called to fetch missing data, False if all from cache.

        """
        day_before_yesterday, end_of_today, end_of_tomorrow = self._sensor_window()

        # API fetch range depends on include_tomorrow flag
        if include_tomorrow:
            fetch_end_time = end_of_tomorrow
            fetch_desc = "end-of-tomorrow"
        else:
            # Only fetch up to end of today (prevents API spam before 13:00)
            fetch_end_time = end_of_today
            fetch_desc = "end-of-today"

        self._log.debug(
            "Sensor data request: fetch %s to %s (%s), return up to %s",
            day_before_yesterday.isoformat(),
            fetch_end_time.isoformat(),
            fetch_desc,
            end_of_tomorrow.isoformat(),
        )

        # Fetch data (may be partial if include_tomorrow=False)
        _intervals, api_called = await self.get_intervals(
            start_time=day_before_yesterday,
            end_time=fetch_end_time,
            track_degraded=True,
        )

        # Return FULL protected range (including any cached tomorrow data)
        # This ensures cached tomorrow data is available even when include_tomorrow=False
        final_intervals = self._get_cached_intervals(
            day_before_yesterday.isoformat(),
            end_of_tomorrow.isoformat(),
        )

        return final_intervals, api_called

    def get_pool_stats(self) -> dict[str, Any]:
        """
        Get statistics about the interval pool.

        Returns comprehensive statistics for diagnostic sensors, separated into:
        - Sensor intervals (protected range: day-before-yesterday to tomorrow)
        - Cache statistics (entire pool including service-requested data)

        Protected Range:
            The protected range covers 4 days at 15-min resolution = 384 intervals.
            These intervals are never evicted by garbage collection.

        Cache Fill Level:
            Shows how full the cache is relative to MAX_CACHE_SIZE (960).
            100% is not bad - just means we're using the available space.
            GC will evict oldest non-protected intervals when limit is reached.

        Returns:
            Dict with sensor intervals, cache stats, and timestamps.

        """
        fetch_groups = self._cache.get_fetch_groups()

        # === Sensor Intervals (Protected Range) ===
        sensor_stats = self._get_sensor_interval_stats()

        # === Cache Statistics (Entire Pool) ===
        cache_total = self._index.count()
        cache_limit = MAX_CACHE_SIZE
        cache_fill_percent = round((cache_total / cache_limit) * 100, 1) if cache_limit > 0 else 0
        cache_extra = max(0, cache_total - sensor_stats["count"])  # Intervals outside protected range

        # === Timestamps ===
        # Last sensor fetch (for protected range data)
        last_sensor_fetch: str | None = None
        oldest_interval: str | None = None
        newest_interval: str | None = None

        if fetch_groups:
            # Find newest fetch group (most recent API call)
            newest_group = max(fetch_groups, key=lambda g: g["fetched_at"])
            last_sensor_fetch = newest_group["fetched_at"].isoformat()

            # Find oldest and newest intervals across all fetch groups
            all_timestamps = list(self._index.get_raw_index().keys())
            if all_timestamps:
                oldest_interval = min(all_timestamps)
                newest_interval = max(all_timestamps)

        return {
            # Sensor intervals (protected range)
            "sensor_intervals_count": sensor_stats["count"],
            "sensor_intervals_expected": sensor_stats["expected"],
            "sensor_intervals_has_gaps": sensor_stats["has_gaps"],
            # Cache statistics
            "cache_intervals_total": cache_total,
            "cache_intervals_limit": cache_limit,
            "cache_fill_percent": cache_fill_percent,
            "cache_intervals_extra": cache_extra,
            # Timestamps
            "last_sensor_fetch": last_sensor_fetch,
            "cache_oldest_interval": oldest_interval,
            "cache_newest_interval": newest_interval,
            # Fetch groups (API calls)
            "fetch_groups_count": len(fetch_groups),
        }

    def _get_sensor_interval_stats(self) -> dict[str, Any]:
        """
        Get statistics for sensor intervals (protected range).

        Protected range: day-before-yesterday 00:00 to day-after-tomorrow 00:00.
        Expected: ~480 intervals (5 days x 96 quarter-hourly slots).

        Returns:
            Dict with count, expected, and has_gaps.

        Note on DST:
            expected_count is derived from UTC-duration arithmetic and will be
            off by ±4 on spring-forward/fall-back days.  has_gaps uses a
            separate UTC-aware consecutive-interval check that is immune to this.

        """
        start_iso, end_iso = self._cache.get_protected_range()
        start_dt = datetime.fromisoformat(start_iso)
        end_dt = datetime.fromisoformat(end_iso)

        # Nominal expected count for diagnostics. On spring-forward days this
        # over-estimates by 4 (the 4 non-existent 02:xx local slots); on
        # fall-back days it under-estimates by 4. The has_gaps flag is
        # determined independently via UTC-aware logic below.
        expected_count = int((end_dt - start_dt).total_seconds() / (15 * 60))

        # Count actual intervals by naive-key iteration (matches index format)
        actual_count = 0
        current_dt = start_dt

        while current_dt < end_dt:
            current_key = current_dt.isoformat()[:19]
            if self._index.contains(current_key):
                actual_count += 1
            current_dt += timedelta(minutes=15)

        return {
            "count": actual_count,
            "expected": expected_count,
            "has_gaps": self._has_real_gaps_in_range(start_iso, end_iso),
        }

    def _has_real_gaps_in_range(self, start_iso: str, end_iso: str) -> bool:
        """
        Check for coverage gaps using UTC-aware consecutive-interval comparison.

        The naive key-counting approach in _get_sensor_interval_stats() visits
        'phantom' timestamps that don't exist on DST spring-forward days
        (e.g. 02:00-02:45 when clocks jump 02:00→03:00).  Those slots are
        permanently absent from the index, producing a false positive every
        spring-forward day until the next HA restart.

        This method avoids the problem by comparing consecutive cached intervals
        via their UTC times: the jump from 01:45+01:00 (CET) to 03:00+02:00
        (CEST) is exactly 15 minutes in UTC, so no gap is reported.

        Boundary comparisons (first/last interval vs start/end of protected
        range) use the naive 19-char local time representation to stay
        consistent with the fixed-offset arithmetic used by get_protected_range().

        Args:
            start_iso: ISO start of the protected range (inclusive).
            end_iso: ISO end of the protected range (exclusive).

        Returns:
            True if a real gap exists, False if the range is fully covered.

        """
        cached_intervals = self._get_cached_intervals(start_iso, end_iso)

        if not cached_intervals:
            return True

        # 1-minute tolerance for scheduling jitter / minor timestamp variations
        tolerance_s = 60

        # Sort by actual UTC time so ordering is correct across DST boundaries
        sorted_intervals = sorted(
            cached_intervals,
            key=lambda x: datetime.fromisoformat(x["startsAt"]),
        )

        # --- Boundary check: gap before first interval ---
        # Compare naive local times so we don't confuse a legitimate +01:00/+02:00
        # offset mismatch (caused by fixed-offset arithmetic in get_protected_range)
        # with a real missing hour.
        first_naive_str = sorted_intervals[0]["startsAt"][:19]
        start_naive_str = start_iso[:19]
        # datetime.fromisoformat on a naive string → naive datetime (intentional)
        first_naive_dt = datetime.fromisoformat(first_naive_str)
        start_naive_dt = datetime.fromisoformat(start_naive_str)
        if (first_naive_dt - start_naive_dt).total_seconds() > 15 * 60 + tolerance_s:
            return True

        # --- Interior check: gap between consecutive intervals (UTC-based) ---
        for i in range(len(sorted_intervals) - 1):
            current_dt = datetime.fromisoformat(sorted_intervals[i]["startsAt"])
            next_dt = datetime.fromisoformat(sorted_intervals[i + 1]["startsAt"])
            diff_s = (next_dt - current_dt).total_seconds()
            if diff_s > 15 * 60 + tolerance_s:
                return True  # Real gap between consecutive intervals

        # --- Boundary check: gap after last interval ---
        # Same naive-time logic as the start boundary.
        last_naive_str = sorted_intervals[-1]["startsAt"][:19]
        end_naive_str = end_iso[:19]
        last_naive_dt = datetime.fromisoformat(last_naive_str)
        end_naive_dt = datetime.fromisoformat(end_naive_str)
        last_end_naive_dt = last_naive_dt + timedelta(minutes=15)
        return (end_naive_dt - last_end_naive_dt).total_seconds() >= 15 * 60

    def _has_gaps_in_protected_range(self) -> bool:
        """
        Check if there are gaps in the protected date range.

        Delegates to _get_sensor_interval_stats() for consistency.

        Returns:
            True if any gaps exist, False if protected range is complete.

        """
        return self._get_sensor_interval_stats()["has_gaps"]

    def _covers_current_interval(self, intervals: list[dict[str, Any]]) -> bool:
        """
        Return True if the cached intervals cover the current moment.

        This is the resilience threshold used during Tibber API outages: as long
        as we still have a price interval for "now", the integration can keep
        serving sensors from locally cached data instead of failing to load.
        Only when the current interval is missing do we treat the cache as
        unusable and let the caller raise (alarm).

        Args:
            intervals: Cached interval dicts (each with a "startsAt" field).

        Returns:
            True if an interval covering the current time exists, False otherwise.

        """
        if not intervals:
            return False

        now = self._time_service.now() if self._time_service else dt_util.now()

        # Collect interval start datetimes (startsAt may be ISO string or datetime)
        starts: list[datetime] = []
        for interval in intervals:
            starts_at = interval.get("startsAt")
            if starts_at is None:
                continue
            start_dt = starts_at if isinstance(starts_at, datetime) else dt_util.parse_datetime(starts_at)
            if start_dt is not None:
                starts.append(start_dt)

        if not starts:
            return False

        starts.sort()

        # An interval covers "now" if start <= now < start + length. The length is
        # derived from the gap to the next interval, capped at one hour so a large
        # gap (missing data) cannot falsely report coverage. This handles both
        # quarter-hourly (15 min) and hourly (60 min) resolutions.
        max_length = timedelta(minutes=INTERVAL_HOURLY)
        for index, start_dt in enumerate(starts):
            if index + 1 < len(starts):
                length = min(starts[index + 1] - start_dt, max_length)
            else:
                length = max_length
            if start_dt <= now < start_dt + length:
                return True

        return False

    def _get_cached_intervals(
        self,
        start_time_iso: str,
        end_time_iso: str,
    ) -> list[dict[str, Any]]:
        """
        Get cached intervals for time range using timestamp index.

        Selects the indexed timestamps that fall inside the range, rather than
        generating the timestamps the range is expected to contain and looking each
        one up. The generating approach had to know the interval length, so it broke
        on anything that did not match its assumptions: a start even seconds off the
        interval grid produced timestamps that matched no key at all and silently
        returned nothing, which is how an off-grid search start turned into an empty
        result for the caller (see resolve_search_range).

        Index keys are naive local timestamps, so a range spanning a DST transition
        selects correctly even though its bounds carry different UTC offsets (e.g.
        +01:00 CET to +02:00 CEST). Comparing the aware datetimes would end the range
        an hour early on spring-forward days.

        IMPORTANT: Returns shallow copies of interval dicts to prevent external
        mutations (e.g., by parse_all_timestamps()) from affecting cached data.
        The Pool cache must remain immutable to ensure consistent behavior.

        Args:
            start_time_iso: ISO timestamp string (inclusive).
            end_time_iso: ISO timestamp string (exclusive).

        Returns:
            List of cached interval dicts in time range (may be empty or incomplete).
            In chronological order. Each dict is a shallow copy.

        """
        result: list[dict[str, Any]] = []
        has_extras = False
        fetch_groups = self._cache.get_fetch_groups()

        for timestamp_key in self._index.keys_in_range(start_time_iso, end_time_iso):
            location = self._index.get(timestamp_key)
            if location is None:  # pragma: no cover - keys come from the index itself
                continue

            fetch_group = fetch_groups[location["fetch_group_index"]]
            interval = fetch_group["intervals"][location["interval_index"]]
            # CRITICAL: Return shallow copy to prevent external mutations
            # (e.g., parse_all_timestamps() converts startsAt to datetime in-place)
            result.append(dict(interval))

            # Also yield DST fall-back extras for this naive timestamp.
            # On fall-back day, 02:xx occurs in both CEST and CET; the CET
            # version was stored in _dst_extras instead of being discarded.
            if timestamp_key in self._dst_extras:
                result.extend(dict(extra) for extra in self._dst_extras[timestamp_key])
                has_extras = True

        if has_extras:
            result.sort(key=lambda interval: datetime.fromisoformat(interval["startsAt"]))

        self._log_details.debug(
            "Retrieved %d intervals from cache (range %s to %s)",
            len(result),
            start_time_iso,
            end_time_iso,
        )

        return result

    def _handle_index_collision(
        self,
        starts_at_normalized: str,
        interval: dict[str, Any],
    ) -> bool:
        """
        Handle a key collision when adding an interval.

        A collision occurs when a new interval shares the same naive local key as one
        already in the index.  Two cases:

        * **True duplicate**: the UTC times are ≤ ``_DST_COLLISION_MAX_SAME_UTC_S``
          apart → normal re-fetch; caller should *touch* the existing entry.
        * **DST fall-back collision**: the UTC times differ by ~3600 s → the same
          local clock time occurs twice (CEST then CET).  Store the new interval in
          ``_dst_extras`` so both are preserved.

        Returns:
            ``True`` if this was a DST fall-back collision (extra stored internally).
            ``False`` if this was a true duplicate (caller should touch existing entry).

        """
        existing_interval = self._indexed_interval(starts_at_normalized)
        if existing_interval is None:
            return False
        existing_dt = datetime.fromisoformat(existing_interval["startsAt"])
        new_dt = datetime.fromisoformat(interval["startsAt"])
        if _is_same_instant(new_dt, existing_dt):
            return False

        self._store_dst_extra(starts_at_normalized, interval)
        return True

    def _store_dst_extra(self, starts_at_normalized: str, interval: dict[str, Any]) -> None:
        """
        Store the second interval of a wall-clock time that a DST fall-back night has twice.

        Re-fetches deliver the same extra again and again: keep one per UTC time, refreshed with the latest data.
        """
        new_dt = datetime.fromisoformat(interval["startsAt"])
        extras = self._dst_extras.setdefault(starts_at_normalized, [])
        for position, extra in enumerate(extras):
            if _is_same_instant(datetime.fromisoformat(extra["startsAt"]), new_dt):
                extras[position] = dict(interval)
                return
        extras.append(dict(interval))
        self._log.debug("DST fall-back: stored extra interval %s", interval["startsAt"])

    def _run_gc(self) -> bool:
        """Run garbage collection and drop DST extras whose indexed interval was evicted."""
        changed = self._gc.run_gc()
        if changed and self._dst_extras:
            self._dst_extras = {key: extras for key, extras in self._dst_extras.items() if self._index.contains(key)}
        return changed

    def _indexed_interval(self, starts_at_normalized: str) -> dict[str, Any] | None:
        """Return the interval the index holds for a normalized timestamp, if any."""
        location = self._index.get(starts_at_normalized)
        if location is None:
            return None
        return self._cache.get_fetch_groups()[location["fetch_group_index"]]["intervals"][location["interval_index"]]

    def _add_intervals(
        self,
        intervals: list[dict[str, Any]],
        fetch_time_iso: str,
    ) -> None:
        """
        Add intervals to the cache as new fetch groups, then run GC.

        Strategy:
        1. Filter out duplicates (intervals already in cache)
        2. Handle "touch" (move cached intervals to new fetch group)
        3. Add new fetch groups to cache: one with the protected days, one with the rest
        4. Update timestamp index
        5. Run GC if needed
        6. Schedule debounced auto-save

        Args:
            intervals: List of interval dicts from API.
            fetch_time_iso: ISO timestamp string when intervals were fetched.

        """
        if not intervals:
            return

        fetch_time_dt = datetime.fromisoformat(fetch_time_iso)

        # Classify intervals: new vs already cached
        new_by_key: dict[str, dict[str, Any]] = {}
        intervals_to_touch = []

        for interval in intervals:
            starts_at_normalized = _normalize_starts_at(interval["startsAt"])
            if not self._index.contains(starts_at_normalized):
                first = new_by_key.setdefault(starts_at_normalized, interval)
                if first["startsAt"] != interval["startsAt"]:
                    # Both 02:xx of a DST fall-back night in one answer
                    self._store_dst_extra(starts_at_normalized, interval)
            elif self._handle_index_collision(starts_at_normalized, interval):
                # DST fall-back: extra stored inside _handle_index_collision, skip touch
                pass
            else:
                intervals_to_touch.append((starts_at_normalized, interval))
                self._log_details.debug(
                    "Interval %s already cached, will touch (update fetch time)",
                    interval["startsAt"],
                )

        # Handle touched intervals: move to new fetch group
        if intervals_to_touch:
            self._touch_intervals(intervals_to_touch, fetch_time_dt)

        # Run GC after touch even if no new intervals — touching creates dead
        # intervals in old fetch groups that should be cleaned up promptly.
        if intervals_to_touch and not new_by_key:
            gc_changed_data = self._run_gc()

            self._log_details.debug(
                "All %d intervals already cached (touched only, GC ran: %s)",
                len(intervals),
                gc_changed_data,
            )

            if intervals_to_touch or gc_changed_data:
                self._schedule_debounced_save()
            return

        new_intervals = sorted(new_by_key.values(), key=lambda x: x["startsAt"])

        # GC keeps or evicts whole groups: history in one group with a protected day would never leave
        protected: list[dict[str, Any]] = []
        unprotected: list[dict[str, Any]] = []
        for interval in new_intervals:
            (protected if self._cache.is_interval_protected(interval) else unprotected).append(interval)
        for group in (unprotected, protected):
            if group:
                fetch_group_index = self._cache.add_fetch_group(group, fetch_time_dt)
                for interval_index, interval in enumerate(group):
                    self._index.add(interval, fetch_group_index, interval_index)

        self._log_details.debug(
            "Added %d new intervals to cache, %d of them protected (fetched at %s)",
            len(new_intervals),
            len(protected),
            fetch_time_iso,
        )

        gc_changed_data = self._run_gc()

        # Schedule debounced auto-save if data changed
        data_changed = len(new_intervals) > 0 or len(intervals_to_touch) > 0 or gc_changed_data
        if data_changed:
            self._schedule_debounced_save()

    def _touch_intervals(
        self,
        intervals_to_touch: list[tuple[str, dict[str, Any]]],
        fetch_time_dt: datetime,
    ) -> None:
        """
        Move cached intervals to new fetch group (update fetch time).

        Creates a new fetch group containing references to existing intervals.
        Updates the index to point to the new fetch group.

        Args:
            intervals_to_touch: List of (normalized_timestamp, interval_dict) tuples.
            fetch_time_dt: Datetime when intervals were fetched.

        """
        fetch_groups = self._cache.get_fetch_groups()

        # Create touch fetch group with existing interval references
        touch_intervals = []
        for starts_at_normalized, _interval in intervals_to_touch:
            # Get existing interval from old fetch group
            location = self._index.get(starts_at_normalized)
            if location is None:
                continue  # Should not happen, but be defensive

            old_group = fetch_groups[location["fetch_group_index"]]
            existing_interval = old_group["intervals"][location["interval_index"]]
            touch_intervals.append(existing_interval)

        # Add touch group to cache
        touch_group_index = self._cache.add_fetch_group(touch_intervals, fetch_time_dt)

        # Update index to point to new fetch group using batch operation
        # This is more efficient than individual remove+add calls
        index_updates = [
            (starts_at_normalized, touch_group_index, interval_index)
            for interval_index, (starts_at_normalized, _) in enumerate(intervals_to_touch)
        ]
        self._index.update_batch(index_updates)

        self._log.debug(
            "Touched %d cached intervals (moved to fetch group %d, fetched at %s)",
            len(intervals_to_touch),
            touch_group_index,
            fetch_time_dt.isoformat(),
        )

    def _schedule_debounced_save(self) -> None:
        """
        Schedule debounced save with configurable delay.

        Cancels existing timer and starts new one if already scheduled.
        This prevents multiple saves during rapid successive changes.
        Does nothing for a pool without auto-save (see __init__).

        """
        if self._hass is None or self._entry_id is None or self._config_entry is None:
            return

        # Cancel existing debounce timer if running
        if self._save_debounce_task is not None and not self._save_debounce_task.done():
            self._save_debounce_task.cancel()
            self._log.debug("Cancelled pending auto-save (new changes detected, resetting timer)")

        self._save_debounce_task = self._config_entry.async_create_background_task(
            self._hass, self._debounced_save_worker(), f"interval_pool_debounce_{self._entry_id}"
        )

    async def _debounced_save_worker(self) -> None:
        """Debounce worker: waits configured delay, then saves if not cancelled."""
        try:
            await asyncio.sleep(DEBOUNCE_DELAY_SECONDS)
            await self._auto_save_pool_state()
        except asyncio.CancelledError:
            self._log.debug("Auto-save timer cancelled (expected - new changes arrived)")
            raise

    async def async_shutdown(self) -> None:
        """Cancel a pending auto-save and wait for it to stop."""
        self._log.debug("Shutting down interval pool")

        # Cancel debounce task if running
        if self._save_debounce_task is not None and not self._save_debounce_task.done():
            self._save_debounce_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._save_debounce_task
            self._log.debug("Cancelled pending auto-save task")

        self._log.debug("Interval pool shutdown complete")

    async def async_forget_range(self, start: datetime, end: datetime) -> int:
        """
        Drop the index entries of every interval starting in [start, end) and persist the pool.

        The intervals stay in their fetch groups, unreachable through the index, until
        garbage collection removes them. Meant for the debug service that simulates
        missing data.

        Returns:
            Number of index entries removed.

        """
        keys = self._index.keys_in_range(start.isoformat(), end.isoformat())
        for key in keys:
            self._index.remove(key)

        await self._auto_save_pool_state()
        return len(keys)

    async def _auto_save_pool_state(self) -> None:
        """Auto-save pool state to storage with lock protection."""
        if self._hass is None or self._entry_id is None:
            return

        async with self._save_lock:
            try:
                pool_state = self.to_dict()
                await async_save_pool_state(self._hass, self._entry_id, pool_state)
                self._log.debug("Auto-saved interval pool for entry %s", self._entry_id)
            except KeyError, TypeError, ValueError:
                self._log.exception("Failed to auto-save interval pool for entry %s", self._entry_id)

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize interval pool state for storage.

        Filters out dead intervals (no longer referenced by index).

        Returns:
            Dictionary containing serialized pool state (only living intervals).

        """
        fetch_groups = self._cache.get_fetch_groups()

        # Serialize fetch groups (only living intervals)
        serialized_fetch_groups = []

        for group_idx, fetch_group in enumerate(fetch_groups):
            living_intervals = []

            for interval_idx, interval in enumerate(fetch_group["intervals"]):
                starts_at_normalized = _normalize_starts_at(interval["startsAt"])

                # Check if interval is still referenced in index
                location = self._index.get(starts_at_normalized)
                # Only keep if index points to THIS position in THIS group
                if (
                    location is not None
                    and location["fetch_group_index"] == group_idx
                    and location["interval_index"] == interval_idx
                ):
                    living_intervals.append(interval)

            # Only serialize groups with living intervals
            if living_intervals:
                serialized_fetch_groups.append(
                    {
                        "fetched_at": fetch_group["fetched_at"].isoformat(),
                        "intervals": living_intervals,
                    }
                )

        return {
            "version": 1,
            "home_id": self._home_id,
            "fetch_groups": serialized_fetch_groups,
            # DST fall-back extras: CET duplicates of fall-back 02:xx intervals.
            # Only non-empty on/after fall-back nights; typically {} all year.
            "dst_extras": self._dst_extras,
            "home_timezone": self._home_timezone,
        }

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        *,
        api: TibberPricesApiClient,
        hass: Any | None = None,
        entry_id: str | None = None,
        config_entry: ConfigEntry | None = None,
        time_service: TibberPricesTimeService | None = None,
        log: TibberPricesLogAdapter | None = None,
    ) -> TibberPricesIntervalPool | None:
        """
        Restore interval pool manager from storage.

        Expects single-home format: {"version": 1, "home_id": "...", "fetch_groups": [...]}
        Old multi-home format is treated as corrupted and returns None.

        Args:
            data: Dictionary containing serialized pool state.
            api: API client for fetching intervals.
            hass: HomeAssistant instance for auto-save (optional).
            entry_id: Config entry ID for auto-save (optional).
            config_entry: Config entry that owns the auto-save task (optional, needed for auto-save).
            time_service: TimeService for time-travel support (optional).
            log: Logger carrying the prefix of the home and view; one with the masked home ID if None.

        Returns:
            Restored TibberPricesIntervalPool instance, or None if format unknown/corrupted.

        """
        # Validate format
        if not data or "home_id" not in data or "fetch_groups" not in data:
            if "homes" in data:
                _LOGGER.info(
                    "Interval pool storage uses old multi-home format (pre-2025-11-25). "
                    "Treating as corrupted. Pool will rebuild from API."
                )
            else:
                _LOGGER.warning("Interval pool storage format unknown or corrupted. Pool will rebuild from API.")
            return None

        home_id = data["home_id"]

        # Create manager with home_id from storage
        manager = cls(
            home_id=home_id,
            api=api,
            hass=hass,
            entry_id=entry_id,
            config_entry=config_entry,
            time_service=time_service,
            log=log,
        )

        # Restore fetch groups to cache
        for serialized_group in data.get("fetch_groups", []):
            fetched_at_dt = datetime.fromisoformat(serialized_group["fetched_at"])
            intervals = serialized_group["intervals"]
            fetch_group_index = manager._cache.add_fetch_group(intervals, fetched_at_dt)

            # Rebuild index for this fetch group
            for interval_index, interval in enumerate(intervals):
                manager._index.add(interval, fetch_group_index, interval_index)

        total_intervals = sum(len(group["intervals"]) for group in manager._cache.get_fetch_groups())
        manager._log.debug(
            "Interval pool restored from storage (%d intervals)",
            total_intervals,
        )

        # Restore DST fall-back extras (CET duplicates of fall-back 02:xx intervals).
        # Typically empty ({}) except in the days following a fall-back night.
        # Stored pools written by affected versions may hold many copies per key (#233): clean them.
        for key, extras in data.get("dst_extras", {}).items():
            primary = manager._indexed_interval(key)
            primary_start = datetime.fromisoformat(primary["startsAt"]) if primary else None
            if cleaned := _clean_dst_extras(extras, primary_start):
                manager._dst_extras[key] = cleaned
        # Before the first fetch, so GC on the restored pool protects the home's days
        if data.get("home_timezone"):
            manager.set_home_timezone(data["home_timezone"])

        return manager
