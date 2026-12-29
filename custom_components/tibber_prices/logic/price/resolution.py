"""Bring hourly prices to the quarter hours every search counts in."""

from datetime import datetime, timedelta
from typing import Any

from custom_components.tibber_prices.logic.const import QUARTER_HOURLY_SINCE
from custom_components.tibber_prices.logic.time import as_utc

_QUARTER_HOUR = timedelta(minutes=15)


def split_hourly_prices(intervals: list[dict[str, Any]], start: datetime, end: datetime) -> list[dict[str, Any]]:
    """
    Return the quarter hours of the intervals that start in [start, end).

    A price from before QUARTER_HOURLY_SINCE holds for an hour and is returned four times, once per quarter
    hour. Prices are per kWh, so energy and cost stay right. A quarter hour that has a price of its own keeps it.

    Args:
        intervals: Price intervals in chronological order, with startsAt as ISO string in the home's time.
        start: Start of the range (inclusive).
        end: End of the range (exclusive).

    """
    since = QUARTER_HOURLY_SINCE.isoformat()
    if not intervals or intervals[0]["startsAt"][:10] >= since:
        return intervals

    first, after = as_utc(start), as_utc(end)
    result: list[dict[str, Any]] = []
    for position, interval in enumerate(intervals):
        if interval["startsAt"][:10] >= since:
            return result + intervals[position:]
        starts_at = datetime.fromisoformat(interval["startsAt"])
        limit = min(after, starts_at.replace(minute=0) + timedelta(hours=1))
        if position + 1 < len(intervals):
            limit = min(limit, datetime.fromisoformat(intervals[position + 1]["startsAt"]))
        while starts_at < limit:
            if starts_at >= first:
                result.append({**interval, "startsAt": starts_at.isoformat()})
            starts_at += _QUARTER_HOUR
    return result
