"""Pure utility functions for coordinator module."""

from datetime import timedelta
import logging
from typing import TYPE_CHECKING, Any, Literal

from homeassistant.util import dt as dt_util

if TYPE_CHECKING:
    from datetime import datetime, tzinfo

    from .time_service import TibberPricesTimeService

_LOGGER = logging.getLogger(__name__)


def get_intervals_for_day_offsets(
    coordinator_data: dict[str, Any] | None,
    offsets: list[int],
    *,
    reference_time: datetime | None = None,
) -> list[dict[str, Any]]:
    """
    Get intervals for specific day offsets from coordinator data.

    This is the core function for filtering intervals by date offset.
    Abstracts the data structure - callers don't need to know where intervals are stored.

    Performance optimized:
    - Date comparison using .date() on datetime objects (fast)
    - Single pass through intervals with date caching
    - Only processes requested offsets

    Time-travel: "today" is not necessarily the real today. The reference date is
    taken from `reference_time`, falling back to the `referenceTime` key that the
    data transformer writes into coordinator data, and only then to real time. A
    time-travel subentry therefore resolves offsets against its shifted clock
    without every caller having to thread a TimeService through.

    Args:
        coordinator_data: Coordinator data dict (typically coordinator.data).
        offsets: List of day offsets relative to today (e.g., [0, 1] for today and tomorrow).
                 Range: -374 to +1 (allows historical comparisons up to one year + one week).
                 0 = today, -1 = yesterday, +1 = tomorrow, -7 = one week ago, etc.
        reference_time: Explicit reference for "today". Overrides the value carried
                 in coordinator_data.

    Returns:
        List of intervals matching the requested day offsets, in chronological order.

    Example:
        # Get only today's intervals
        today_intervals = get_intervals_for_day_offsets(coordinator.data, [0])

        # Get today and tomorrow
        future_intervals = get_intervals_for_day_offsets(coordinator.data, [0, 1])

        # Get all available intervals
        all = get_intervals_for_day_offsets(coordinator.data, [-1, 0, 1])

        # Compare last week with same week one year ago
        comparison = get_intervals_for_day_offsets(coordinator.data, [-7, -371])

    """
    if not coordinator_data:
        return []

    # Validate offsets are within acceptable range
    min_offset = -374  # One year + one week for comparisons
    max_offset = 1  # Tomorrow (we don't have data further in the future)

    # Extract intervals from coordinator data structure (priceInfo is now a list)
    all_intervals = coordinator_data.get("priceInfo", [])

    if not all_intervals:
        return []

    # Resolve the reference date: explicit argument > value carried in the data
    # (set by the transformer, shifted for time-travel subentries) > real time.
    reference = reference_time or coordinator_data.get("referenceTime") or dt_util.now()
    today_date = dt_util.as_local(reference).date()

    # Build set of target dates based on requested offsets
    target_dates = set()
    for offset in offsets:
        # Silently clamp offsets to valid range (don't fail on invalid input)
        if offset < min_offset or offset > max_offset:
            continue
        target_date = today_date + timedelta(days=offset)
        target_dates.add(target_date)

    if not target_dates:
        return []

    # Filter intervals matching target dates
    # Optimized: single pass, date() called once per interval
    result = []
    for interval in all_intervals:
        starts_at = interval.get("startsAt")
        if not starts_at:
            continue

        # Handle both datetime objects and strings (for flexibility)
        if isinstance(starts_at, str):
            # Parse if string (should be rare after parse_all_timestamps)
            starts_at = dt_util.parse_datetime(starts_at)
            if not starts_at:
                continue
            starts_at = dt_util.as_local(starts_at)

        # Fast date comparison using datetime.date()
        interval_date = starts_at.date()
        if interval_date in target_dates:
            result.append(interval)

    return result


def get_tomorrow_status(
    coordinator_data: dict[str, Any] | None,
    *,
    time: TibberPricesTimeService,
) -> Literal["none", "partial", "full"]:
    """
    Tell how much of tomorrow's prices the data holds.

    Tomorrow counts as available only when every interval of the day Tibber
    publishes is there, in the home's timezone, which may differ from Home
    Assistant's; the expected count follows DST (92, 96 or 100 quarter hours).
    "Today" is taken from `time`, so a time-travel view checks its own tomorrow.

    Args:
        coordinator_data: Coordinator data dict holding `priceInfo`.
        time: The coordinator's TibberPricesTimeService.

    Returns:
        "none" without a single interval of tomorrow, "full" with the whole day,
        "partial" in between.

    """
    return get_tomorrow_coverage(coordinator_data, time=time)[1]


def get_tomorrow_coverage(
    coordinator_data: dict[str, Any] | None,
    *,
    time: TibberPricesTimeService,
) -> tuple[int, Literal["none", "partial", "full"]]:
    """Count tomorrow's intervals and tell what share of the day they cover, as `get_tomorrow_status` does."""
    start, end = time.get_home_day_boundaries(1)
    count = 0
    for interval in (coordinator_data or {}).get("priceInfo") or []:
        starts_at = interval.get("startsAt")
        if isinstance(starts_at, str):
            starts_at = dt_util.parse_datetime(starts_at)
        if starts_at is not None and start <= starts_at < end:
            count += 1
    if not count:
        return 0, "none"
    expected = (end.astimezone(dt_util.UTC) - start.astimezone(dt_util.UTC)) // time.get_interval_duration()
    return count, "full" if count >= expected else "partial"


def find_home_timezone(user_data: dict[str, Any] | None, home_id: str) -> tzinfo | None:
    """Return the home's timezone from the viewer query, or None when it is missing or unknown."""
    viewer = (user_data or {}).get("viewer") or {}
    for home in viewer.get("homes") or []:
        if home.get("id") == home_id and (name := home.get("timeZone")):
            return dt_util.get_time_zone(name)
    return None


def parse_all_timestamps(price_data: dict[str, Any], *, time: TibberPricesTimeService) -> dict[str, Any]:
    """
    Parse all API timestamp strings to datetime objects.

    This is the SINGLE place where we convert API strings to datetime objects.
    After this, all code works with datetime objects, not strings.

    Performance: ~200 timestamps parsed ONCE instead of multiple times per update cycle.

    Args:
        price_data: Raw API data with string timestamps (single-home structure)
        time: TibberPricesTimeService for parsing

    Returns:
        Same structure but with datetime objects instead of strings

    """
    if not price_data:
        return price_data

    # Single-home structure: price_info is a flat list of intervals
    price_info = price_data.get("price_info", [])

    # Skip if price_info is not a list (empty or invalid)
    if not isinstance(price_info, list):
        return price_data

    # Parse timestamps in flat interval list
    for interval in price_info:
        if (starts_at_str := interval.get("startsAt")) and isinstance(starts_at_str, str):
            # Parse once, convert to local timezone, store as datetime object
            interval["startsAt"] = time.parse_and_localize(starts_at_str)
            # If already datetime (e.g., from cache), skip parsing

    return price_data
