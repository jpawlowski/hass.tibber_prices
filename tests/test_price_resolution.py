"""Splitting hourly prices into quarter hours."""

from datetime import datetime, timedelta
from itertools import pairwise
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.logic.price.resolution import split_hourly_prices

BERLIN = ZoneInfo("Europe/Berlin")
DAY = datetime(2025, 9, 10, tzinfo=BERLIN)


def _interval(start: str, total: float = 0.2) -> dict[str, object]:
    return {"startsAt": start, "total": total, "energy": 0.1, "tax": 0.1, "level": "CHEAP"}


@pytest.mark.unit
def test_hour_becomes_four_quarter_hours_with_the_same_price() -> None:
    """Every field but the start is kept, and the original is not changed."""
    hour = _interval("2025-09-10T03:00:00.000+02:00")

    quarters = split_hourly_prices([hour], DAY, DAY + timedelta(days=1))

    assert quarters == [_interval(f"2025-09-10T03:{minute}:00+02:00") for minute in ("00", "15", "30", "45")]
    assert hour["startsAt"] == "2025-09-10T03:00:00.000+02:00"


@pytest.mark.unit
def test_quarter_hourly_prices_are_returned_as_they_are() -> None:
    """A gap after the change stays a gap."""
    intervals = [_interval("2025-10-01T00:00:00+02:00"), _interval("2025-10-01T01:00:00+02:00")]

    assert split_hourly_prices(intervals, DAY, DAY + timedelta(days=30)) is intervals


@pytest.mark.unit
def test_quarter_hour_with_its_own_price_is_not_covered_by_the_one_before() -> None:
    """A price holds until the next one or the end of its hour."""
    intervals = [_interval(f"2025-09-10T03:{minute}:00+02:00", total) for minute, total in (("00", 0.1), ("15", 0.2))]

    quarters = split_hourly_prices(intervals, DAY, DAY + timedelta(days=1))

    assert [quarter["startsAt"][14:16] for quarter in quarters] == ["00", "15", "30", "45"]
    assert [quarter["total"] for quarter in quarters] == [0.1, 0.2, 0.2, 0.2]


@pytest.mark.unit
@pytest.mark.parametrize(("day", "hours"), [("2025-03-30", 23), ("2024-10-27", 25)])
def test_days_of_a_clock_change_have_all_their_quarter_hours(day: str, hours: int) -> None:
    """The split steps in real time through the missing and the repeated hour."""
    start = datetime.fromisoformat(day).replace(tzinfo=BERLIN)
    moments = [(start.astimezone(ZoneInfo("UTC")) + timedelta(hours=hour)).astimezone(BERLIN) for hour in range(hours)]

    quarters = split_hourly_prices(
        [_interval(moment.isoformat()) for moment in moments], start, start + timedelta(days=1)
    )

    starts = [datetime.fromisoformat(str(quarter["startsAt"])) for quarter in quarters]
    assert len(starts) == hours * 4
    assert {after - before for before, after in pairwise(starts)} == {timedelta(minutes=15)}
