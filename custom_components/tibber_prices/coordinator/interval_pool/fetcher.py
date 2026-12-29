"""Interval fetcher - coverage check and API coordination for interval pool."""

from datetime import UTC, datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.util import dt as dt_util

from .routing import get_price_intervals_for_range

if TYPE_CHECKING:
    from collections.abc import Callable

    from custom_components.tibber_prices.api import TibberPricesApiClient
    from custom_components.tibber_prices.utils.log_adapter import TibberPricesLogAdapter

    from .cache import TibberPricesIntervalPoolFetchGroupCache
    from .index import TibberPricesIntervalPoolTimestampIndex

_LOGGER = logging.getLogger(__name__)
_LOGGER_DETAILS = logging.getLogger(__name__ + ".details")

# Resolution change in the home's local time (hourly before, quarter-hourly after)
RESOLUTION_CHANGE_LOCAL = datetime(2025, 10, 1)

# Interval lengths in minutes
INTERVAL_HOURLY = 60
INTERVAL_QUARTER_HOURLY = 15

# Minimum gap sizes in seconds
MIN_GAP_HOURLY = 3600  # 1 hour
MIN_GAP_QUARTER_HOURLY = 900  # 15 minutes

# Tolerance for time comparisons (±1 minute for floating point/timezone issues)
TIME_TOLERANCE_MINUTES = 1


def _as_aware(value: datetime) -> datetime:
    """Return value timezone-aware; a naive datetime is read as UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _is_quarter_hourly(start: datetime) -> bool:
    """Return True if the interval starting then, in the home's local time, is a quarter hour long."""
    return start.replace(tzinfo=None) >= RESOLUTION_CHANGE_LOCAL


class TibberPricesIntervalPoolFetcher:
    """Fetch missing intervals from API based on coverage check."""

    def __init__(
        self,
        api: TibberPricesApiClient,
        cache: TibberPricesIntervalPoolFetchGroupCache,
        index: TibberPricesIntervalPoolTimestampIndex,
        home_id: str,
        *,
        log: TibberPricesLogAdapter,
    ) -> None:
        """
        Initialize fetcher.

        Args:
            api: API client for Tibber GraphQL queries.
            cache: Fetch group cache for storage operations.
            index: Timestamp index for gap detection.
            home_id: Tibber home ID for API calls.
            log: Logger carrying the prefix of the home and view.

        """
        self._api = api
        self._cache = cache
        self._index = index
        self._home_id = home_id
        self._log = log.for_logger(_LOGGER)
        self._log_details = log.for_logger(_LOGGER_DETAILS)

    def check_coverage(
        self,
        cached_intervals: list[dict[str, Any]],
        start_time_iso: str,
        end_time_iso: str,
    ) -> list[tuple[str, str]]:
        """
        Check cache coverage and find missing time ranges.

        This method minimizes API calls by:
        1. Finding all gaps in cached intervals
        2. Treating each cached interval as a discrete timestamp
        3. Gaps are time ranges between consecutive cached timestamps

        Handles both resolutions:
        - Pre-2025-10-01: Hourly intervals (:00:00 only)
        - Post-2025-10-01: Quarter-hourly intervals (:00:00, :15:00, :30:00, :45:00)
        - DST transitions (23h/25h days)

        The API requires an interval count (first: X parameter).
        For historical data (pre-2025-10-01), Tibber only stored hourly prices.
        The API returns whatever intervals exist for the requested period.

        Args:
            cached_intervals: List of cached intervals (may be empty).
            start_time_iso: ISO timestamp string (inclusive).
            end_time_iso: ISO timestamp string (exclusive).

        Returns:
            List of (start_iso, end_iso) tuples representing missing ranges.
            Each tuple represents a continuous time span that needs fetching.

        Example:
            Requested: 2025-11-13T00:00:00 to 2025-11-13T02:00:00
            Cached: [00:00, 00:15, 01:30, 01:45]
            Gaps: [(00:15, 01:30)] - missing intervals between groups

        """
        if not cached_intervals:
            # No cache → fetch entire range
            return [(start_time_iso, end_time_iso)]

        # Filter and sort cached intervals within requested range.
        # Compare real instants, not ISO strings: on a DST fall-back day 02:00+02:00 and
        # 02:00+01:00 sort the wrong way round as text and fake gaps between them.
        # A naive bound is read as UTC, like in the range handling further down.
        start_time_dt = _as_aware(datetime.fromisoformat(start_time_iso))
        end_time_dt = _as_aware(datetime.fromisoformat(end_time_iso))
        parsed_intervals: list[tuple[datetime, dict[str, Any]]] = []
        for interval in cached_intervals:
            interval_dt = datetime.fromisoformat(interval["startsAt"])
            if start_time_dt <= interval_dt < end_time_dt:
                parsed_intervals.append((interval_dt, interval))
        parsed_intervals.sort(key=lambda pair: pair[0])
        sorted_intervals = [interval for _, interval in parsed_intervals]

        if not sorted_intervals:
            # All cached intervals are outside requested range
            return [(start_time_iso, end_time_iso)]

        missing_ranges = []

        first_cached_dt = parsed_intervals[0][0]

        # Check gap before first cached interval.
        #
        # The gap must span at least one whole interval to be worth fetching, the
        # same rule the trailing gap uses. A shorter gap means the range simply
        # starts partway into an interval - a start of 14:47 sits 13 minutes before
        # the 15:00 interval, yet no interval begins in between. Reporting that as
        # missing would request a range the API cannot fill, so the gap would survive
        # every fetch and the same range would be requested again on every call.
        min_leading_gap_seconds = MIN_GAP_QUARTER_HOURLY if _is_quarter_hourly(first_cached_dt) else MIN_GAP_HOURLY
        time_diff_before_first = (first_cached_dt - start_time_dt).total_seconds()
        if time_diff_before_first >= min_leading_gap_seconds:
            missing_ranges.append((start_time_iso, sorted_intervals[0]["startsAt"]))
            self._log_details.debug(
                "Missing range before first cached interval: %s to %s (%.1f seconds, need >= %d)",
                start_time_iso,
                sorted_intervals[0]["startsAt"],
                time_diff_before_first,
                min_leading_gap_seconds,
            )

        # Check gaps between consecutive cached intervals
        for i in range(len(sorted_intervals) - 1):
            current_dt, current_interval = parsed_intervals[i]
            next_dt, next_interval = parsed_intervals[i + 1]

            current_start = current_interval["startsAt"]
            next_start = next_interval["startsAt"]

            # Calculate time difference in minutes
            time_diff_minutes = (next_dt - current_dt).total_seconds() / 60

            # Determine expected interval length based on date
            expected_interval_minutes = INTERVAL_QUARTER_HOURLY if _is_quarter_hourly(current_dt) else INTERVAL_HOURLY

            # Only create gap if intervals are NOT consecutive
            if time_diff_minutes > expected_interval_minutes + TIME_TOLERANCE_MINUTES:
                # Gap exists - missing intervals between them
                # Missing range starts AFTER current interval ends
                current_interval_end = current_dt + timedelta(minutes=expected_interval_minutes)
                missing_ranges.append((current_interval_end.isoformat(), next_start))
                self._log_details.debug(
                    "Missing range between cached intervals: %s (ends at %s) to %s (%.1f min, expected %d min)",
                    current_start,
                    current_interval_end.isoformat(),
                    next_start,
                    time_diff_minutes,
                    expected_interval_minutes,
                )

        # Check gap after last cached interval
        # An interval's startsAt time represents the START of that interval.
        # The interval covers [startsAt, startsAt + interval_length).
        # So the last interval ENDS at (startsAt + interval_length), not at startsAt!
        last_cached_dt = parsed_intervals[-1][0]

        # Calculate when the last interval ENDS
        interval_minutes = INTERVAL_QUARTER_HOURLY if _is_quarter_hourly(last_cached_dt) else INTERVAL_HOURLY
        last_interval_end_dt = last_cached_dt + timedelta(minutes=interval_minutes)

        # Only create gap if there's uncovered time AFTER the last interval ends
        time_diff_after_last = (end_time_dt - last_interval_end_dt).total_seconds()

        # Need at least one full interval of gap
        min_gap_seconds = MIN_GAP_QUARTER_HOURLY if _is_quarter_hourly(last_cached_dt) else MIN_GAP_HOURLY
        if time_diff_after_last >= min_gap_seconds:
            # Missing range starts AFTER the last cached interval ends
            missing_ranges.append((last_interval_end_dt.isoformat(), end_time_iso))
            self._log_details.debug(
                "Missing range after last cached interval: %s (ends at %s) to %s (%.1f seconds, need >= %d)",
                sorted_intervals[-1]["startsAt"],
                last_interval_end_dt.isoformat(),
                end_time_iso,
                time_diff_after_last,
                min_gap_seconds,
            )

        if not missing_ranges:
            self._log.debug(
                "Full coverage - all intervals cached for range %s to %s",
                start_time_iso,
                end_time_iso,
            )
        return missing_ranges

    async def fetch_missing_ranges(
        self,
        user_data: dict[str, Any],
        missing_ranges: list[tuple[str, str]],
        *,
        on_intervals_fetched: Callable[[list[dict[str, Any]], str], None] | None = None,
    ) -> list[list[dict[str, Any]]]:
        """
        Fetch missing intervals from API.

        Makes API calls per missing range, but skips redundant calls when a
        previous fetch already returned every interval of a subsequent range.
        This is common for the PRICE_INFO endpoint which returns ALL available
        intervals (~384) regardless of the requested range.

        Args:
            user_data: User data dict containing home metadata.
            missing_ranges: List of (start_iso, end_iso) tuples to fetch.
            on_intervals_fetched: Optional callback for each fetch result.
                                Receives (intervals, fetch_time_iso).

        Returns:
            List of interval lists, one per range that was fetched.

        Raises:
            TibberPricesApiClientError: If API calls fail.

        """
        fetch_time_iso = dt_util.now().isoformat()
        all_fetched_intervals: list[list[dict[str, Any]]] = []

        # What earlier answers brought, to skip a range one of them already filled
        fetched: list[dict[str, Any]] = []

        for idx, (missing_start_iso, missing_end_iso) in enumerate(missing_ranges, start=1):
            # Check if a previous fetch already covered this range
            if fetched and not self.check_coverage(fetched, missing_start_iso, missing_end_iso):
                self._log_details.debug(
                    "Range %s to %s already covered by previous fetch, skipping API call (%d/%d)",
                    missing_start_iso,
                    missing_end_iso,
                    idx,
                    len(missing_ranges),
                )
                continue

            self._log_details.debug(
                "Fetching from Tibber API (%d/%d): range %s to %s",
                idx,
                len(missing_ranges),
                missing_start_iso,
                missing_end_iso,
            )

            # Parse ISO strings back to datetime for API call
            missing_start_dt = datetime.fromisoformat(missing_start_iso)
            missing_end_dt = datetime.fromisoformat(missing_end_iso)

            # Fetch intervals from API - routing returns ALL intervals (unfiltered)
            fetched_intervals = await get_price_intervals_for_range(
                api_client=self._api,
                home_id=self._home_id,
                user_data=user_data,
                start_time=missing_start_dt,
                end_time=missing_end_dt,
            )

            all_fetched_intervals.append(fetched_intervals)

            fetched += fetched_intervals

            self._log_details.debug(
                "Received %d intervals from Tibber API",
                len(fetched_intervals),
            )

            # Notify callback if provided (for immediate caching)
            if on_intervals_fetched:
                on_intervals_fetched(fetched_intervals, fetch_time_iso)

        return all_fetched_intervals
