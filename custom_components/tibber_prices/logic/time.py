"""What the computation needs from the clock, without Home Assistant."""

from datetime import UTC, datetime, timedelta
from typing import Protocol


class TimeSource(Protocol):
    """The time-dependent methods of the coordinator's time service that logic/ calls."""

    def now(self) -> datetime:
        """Return the reference time in the home's timezone."""
        ...

    def start_of_local_day(self, dt: datetime | None = None) -> datetime:
        """Return midnight of the day of `dt` (default: the reference time)."""
        ...

    def get_interval_time(self, interval: dict) -> datetime | None:
        """Return the parsed start of an interval in the home's timezone."""
        ...

    def get_interval_duration(self) -> timedelta:
        """Return the length of one interval."""
        ...

    def get_interval_end(self, start: datetime) -> datetime:
        """Return the end of the interval that begins at `start`."""
        ...

    def is_time_in_period(self, start: datetime, end: datetime, check_time: datetime | None = None) -> bool:
        """Return whether `check_time` (default: the reference time) falls in [start, end)."""
        ...

    def minutes_to_intervals(self, minutes: int) -> int:
        """Convert minutes to a number of intervals, rounded down."""
        ...


def shift_real_time(moment: datetime, delta: timedelta) -> datetime:
    """
    Return `moment` moved by `delta` of real time, in the timezone of `moment`.

    Stepped in UTC: within one zone Python adds by wall clock, so a quarter hour after the
    first 02:45 on the night the clocks go back would be 03:00, an hour too late.
    """
    return (moment.astimezone(UTC) + delta).astimezone(moment.tzinfo)


def as_utc(moment: datetime) -> datetime:
    """Return the aware `moment` in UTC."""
    return moment.astimezone(UTC)
