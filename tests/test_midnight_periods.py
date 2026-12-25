"""Test the assignment of periods that cross midnight with group_periods_by_start_day()."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.logic.period_handlers.relaxation import _days_covered, group_periods_by_start_day


@pytest.fixture
def base_date() -> datetime:
    """Provide base date for tests."""
    return datetime(2025, 11, 21, 0, 0, 0, tzinfo=ZoneInfo("Europe/Berlin"))


def create_test_period(start_hour: int, end_hour: int, base_date: datetime) -> dict:
    """Create a test period dict."""
    start = base_date.replace(hour=start_hour, minute=0, second=0, microsecond=0)

    # Handle periods crossing midnight
    if end_hour < start_hour:
        end = (base_date + timedelta(days=1)).replace(hour=end_hour, minute=0, second=0, microsecond=0)
    else:
        end = base_date.replace(hour=end_hour, minute=0, second=0, microsecond=0)

    return {
        "start": start,
        "end": end,
        "duration_minutes": int((end - start).total_seconds() / 60),
        "price_median": 25.5,
    }


@pytest.mark.unit
def test_period_within_single_day(base_date: datetime) -> None:
    """Test period completely within one day (10:00-14:00)."""
    periods = [create_test_period(10, 14, base_date)]

    result = group_periods_by_start_day(periods)

    assert len(result) == 1, f"Expected 1 day, got {len(result)}"


@pytest.mark.unit
def test_period_crossing_midnight(base_date: datetime) -> None:
    """A period crossing midnight (23:00-02:00) belongs to the day it starts on."""
    periods = [create_test_period(23, 2, base_date)]

    result = group_periods_by_start_day(periods)

    assert list(result) == [base_date.date()]


@pytest.mark.unit
def test_period_ending_at_midnight_does_not_belong_to_the_next_day(base_date: datetime) -> None:
    """A period that ends exactly at 00:00 covers no interval of the next day."""
    period = {
        "start": base_date.replace(hour=23),
        "end": base_date + timedelta(days=1),
        "duration_minutes": 60,
        "price_median": 25.5,
    }

    result = group_periods_by_start_day([period])

    assert list(result) == [base_date.date()]


@pytest.mark.unit
def test_multiple_periods_with_midnight_crossing(base_date: datetime) -> None:
    """Of three periods, the one crossing midnight (22:00-03:00) counts only for its start day."""
    periods = [
        create_test_period(8, 12, base_date),
        create_test_period(14, 18, base_date),
        create_test_period(22, 3, base_date),
    ]

    result = group_periods_by_start_day(periods)

    assert len(result[base_date.date()]) == 3
    assert (base_date + timedelta(days=1)).date() not in result


@pytest.mark.unit
def test_period_spanning_three_days(base_date: datetime) -> None:
    """A period spanning three days (22:00 day 1 - 02:00 day 3) belongs to day 1 only."""
    day3 = base_date + timedelta(days=2)
    period = {
        "start": base_date.replace(hour=22, minute=0),
        "end": day3.replace(hour=2, minute=0),
        "duration_minutes": int((day3.replace(hour=2) - base_date.replace(hour=22)).total_seconds() / 60),
        "price_median": 25.5,
    }

    result = group_periods_by_start_day([period])

    assert list(result) == [base_date.date()]


@pytest.mark.unit
def test_min_periods_scenario(base_date: datetime) -> None:
    """With min_periods=2, yesterday's midnight-crosser counts for yesterday and leaves today at one period."""
    yesterday = base_date - timedelta(days=1)
    periods = [
        create_test_period(10, 14, yesterday),
        create_test_period(23, 2, yesterday),
        create_test_period(15, 19, base_date),
    ]

    result = group_periods_by_start_day(periods)

    assert len(result[yesterday.date()]) == 2
    assert len(result[base_date.date()]) == 1


@pytest.mark.unit
def test_fallback_sees_a_day_as_covered_only_if_a_period_reaches_into_it(base_date: datetime) -> None:
    """The min-duration fallback leaves a day alone that the previous day's period runs into, not one it only touches."""
    tomorrow = base_date + timedelta(days=1)
    until_midnight = {"start": base_date.replace(hour=23), "end": tomorrow}

    assert _days_covered([until_midnight]) == {base_date.date()}
    assert _days_covered([create_test_period(23, 2, base_date)]) == {base_date.date(), tomorrow.date()}
