"""Lookups in the coordinator data that need the home timezone."""

from datetime import UTC, datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService

from custom_components.tibber_prices.coordinator.helpers import get_intervals_for_day_offsets
from homeassistant.util import dt as dt_util


def find_price_data_for_interval(
    coordinator_data: dict,
    target_time: datetime,
    *,
    time: TibberPricesTimeService,
) -> dict | None:
    """
    Find the price data for a specific 15-minute interval timestamp.

    Args:
        coordinator_data: The coordinator data dict
        target_time: The target timestamp to find price data for
        time: TibberPricesTimeService instance (required)

    Returns:
        Price data dict if found, None otherwise

    """
    # Round to nearest quarter-hour to handle edge cases where we're called
    # slightly before the boundary (e.g., 14:59:59.999 → 15:00:00)
    # Compared in UTC: in one zone the repeated hour when clocks go back would match the first
    # one, and an interval parsed before the home's timezone was known still matches
    rounded_time = time.round_to_nearest_quarter(target_time).astimezone(UTC)

    # Get all intervals (yesterday, today, tomorrow) via helper
    all_intervals = get_intervals_for_day_offsets(coordinator_data, [-1, 0, 1], time=time)

    for price_data in all_intervals:
        starts_at = time.get_interval_time(price_data)
        if starts_at is not None and starts_at.astimezone(UTC) == rounded_time:
            return price_data

    return None


def find_level_run_times(
    intervals: list[dict],
    current_start: datetime,
    level_groups: dict[str, frozenset[str]],
    *,
    time: TibberPricesTimeService,
) -> dict[str, tuple[datetime | None, datetime | None]]:
    """
    Find when a run of intervals within a level group ends, and when the next one starts.

    A run is a sequence of directly consecutive intervals whose (gap-smoothed) price level
    is in a group, e.g. CHEAP or VERY_CHEAP. Used to tell users how long prices stay cheap,
    independently of the best price period, which can be shorter or longer.

    Args:
        intervals: Enriched price intervals (any order)
        current_start: Start of the current interval
        level_groups: Groups to evaluate by name, e.g. {"cheap": CHEAP_PRICE_LEVELS}
        time: TibberPricesTimeService instance (required)

    Returns:
        Per group name (until, next_start):
        until: End of the run that contains the current interval. None if the current
            interval is not in the group, or if the run reaches the end of the available
            data or a gap in it: then its real end is not known yet.
        next_start: Start of the next run after the current interval (and after the
            current run, if any), None if there is none in the available data.

    """
    duration = time.get_interval_duration()
    # Sort and compare in UTC: local times in the same zone ignore the DST fold, so the
    # repeated hour at the fall-back would interleave with the first one
    timeline = sorted(
        (
            (dt_util.as_utc(starts_at), starts_at, interval.get("level"))
            for interval in intervals
            if (starts_at := time.get_interval_time(interval)) is not None
        ),
        key=lambda entry: entry[0],
    )
    current_utc = dt_util.as_utc(current_start)
    start_index = next((i for i, entry in enumerate(timeline) if entry[0] >= current_utc), len(timeline))

    def follows(index: int) -> bool:
        """Whether the interval after `index` exists and starts right where it ends."""
        return index + 1 < len(timeline) and timeline[index + 1][0] - timeline[index][0] == duration

    results: dict[str, tuple[datetime | None, datetime | None]] = {}
    for name, levels in level_groups.items():
        index = start_index
        until = None
        if index < len(timeline) and timeline[index][0] == current_utc and timeline[index][2] in levels:
            while follows(index) and timeline[index + 1][2] in levels:
                index += 1
            # Only a level change inside known data is a real end
            if follows(index):
                until = time.as_local(timeline[index][0] + duration)
            index += 1
        next_start = next((local for _, local, level in timeline[index:] if level in levels), None)
        results[name] = (until, next_start)
    return results
