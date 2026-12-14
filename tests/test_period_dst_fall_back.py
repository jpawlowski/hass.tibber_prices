"""Periods across the repeated hour when the clocks go back, 25 October 2026 in Europe/Berlin (02:00-03:00 twice)."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, tzinfo
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.coordinator.period_handlers import (
    TibberPricesPeriodConfig,
    calculate_periods_with_relaxation,
)
from custom_components.tibber_prices.coordinator.period_handlers.core import _period_belongs_to_side
from custom_components.tibber_prices.coordinator.period_handlers.period_overlap import touches_any_period
from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
from custom_components.tibber_prices.service_actions.find_cheapest_schedule import _find_cheapest_window_in_pool
from custom_components.tibber_prices.service_actions.helpers import build_response_interval
from custom_components.tibber_prices.utils.price_window import group_intervals_into_segments
from homeassistant.util import dt as dt_util

BERLIN = ZoneInfo("Europe/Berlin")
DAY_START = datetime(2026, 10, 24, 22, 0, tzinfo=UTC)  # 25 October, 00:00 CEST
DAY_INTERVALS = 100  # 25 hours
# 02:30 CEST to 03:00 CET: the last half of the first 02:xx and the whole second one
WINDOW_START = datetime(2026, 10, 25, 0, 30, tzinfo=UTC)
WINDOW_END = datetime(2026, 10, 25, 2, 0, tzinfo=UTC)


@pytest.fixture(params=[UTC, BERLIN], ids=["ha_utc", "ha_berlin"])
def home_assistant_zone(request: pytest.FixtureRequest) -> Iterator[tzinfo]:
    """Run Home Assistant in UTC (Docker's default) and in the home's own zone."""
    previous = dt_util.get_default_time_zone()
    dt_util.set_default_time_zone(request.param)
    yield request.param
    dt_util.set_default_time_zone(previous)


def _fall_back_day(window_price: float, other_price: float) -> list[dict]:
    """Quarter hours of 25 October in the home's zone, one price inside the window and a wavy one outside."""
    intervals = []
    for i in range(DAY_INTERVALS):
        start = DAY_START + timedelta(minutes=15 * i)
        price = window_price if WINDOW_START <= start < WINDOW_END else other_price + 0.001 * (i % 7)
        intervals.append(
            {
                "startsAt": start.astimezone(BERLIN),
                "total": price,
                "_original_price": price,
                "level": "NORMAL",
                "rating_level": "NORMAL",
            }
        )
    return intervals


def _periods(intervals: list[dict], *, reverse_sort: bool) -> list[dict]:
    time = TibberPricesTimeService(datetime(2026, 10, 25, 0, 0, tzinfo=BERLIN), home_timezone=BERLIN)
    config = TibberPricesPeriodConfig(
        flex=0.15,
        min_distance_from_avg=5.0,
        min_period_length=30,
        reverse_sort=reverse_sort,
    )
    result = calculate_periods_with_relaxation(
        intervals,
        config=config,
        enable_relaxation=False,
        min_periods=1,
        max_relaxation_attempts=1,
        should_show_callback=lambda _: True,
        time=time,
        config_entry=Mock(),
    )
    return result["periods"]


@pytest.mark.unit
@pytest.mark.usefixtures("home_assistant_zone")
@pytest.mark.parametrize(
    ("window_price", "other_price", "reverse_sort"),
    [
        pytest.param(0.10, 0.30, False, id="best_price"),
        pytest.param(0.50, 0.30, True, id="peak_price"),
    ],
)
def test_period_spans_the_repeated_hour(window_price: float, other_price: float, *, reverse_sort: bool) -> None:
    """The period runs from 02:30 CEST through both 02:xx hours to 03:00 CET: six intervals, 90 minutes."""
    periods = _periods(_fall_back_day(window_price, other_price), reverse_sort=reverse_sort)

    assert [(p["start"], p["end"], p["duration_minutes"], p["period_interval_count"]) for p in periods] == [
        (WINDOW_START.astimezone(BERLIN), WINDOW_END.astimezone(BERLIN), 90, 6)
    ]
    assert periods[0]["start"].utcoffset() == timedelta(hours=2)
    assert periods[0]["end"].utcoffset() == timedelta(hours=1)


@pytest.mark.unit
def test_periods_in_the_two_02_hours_do_not_touch() -> None:
    """02:00-02:30 CEST and 02:00-02:30 CET are an hour apart, though their wall-clock times are the same."""
    first = {
        "start": datetime(2026, 10, 25, 0, 0, tzinfo=UTC).astimezone(BERLIN),
        "end": datetime(2026, 10, 25, 0, 30, tzinfo=UTC).astimezone(BERLIN),
    }
    second = {
        "start": datetime(2026, 10, 25, 1, 0, tzinfo=UTC).astimezone(BERLIN),
        "end": datetime(2026, 10, 25, 1, 30, tzinfo=UTC).astimezone(BERLIN),
    }

    assert not touches_any_period(second, [first])


@pytest.mark.unit
def test_schedule_window_runs_through_the_repeated_hour() -> None:
    """Four quarter hours from 02:30 CEST are contiguous, and the last ends at 02:30 CET, not 03:30."""
    pool = [{"startsAt": (DAY_START + timedelta(minutes=15 * i)).astimezone(BERLIN), "total": 0.30} for i in range(12)]
    for interval in pool[10:]:
        interval["total"] = 0.10  # 02:30 and 02:45 CEST
    pool.extend(
        {"startsAt": (WINDOW_START + timedelta(minutes=15 * (2 + i))).astimezone(BERLIN), "total": 0.10}
        for i in range(2)
    )  # 02:00 and 02:15 CET

    assert _find_cheapest_window_in_pool(pool, 4, [True] * len(pool)) == (10, 14)


@pytest.mark.unit
def test_response_interval_ends_a_quarter_hour_after_its_start() -> None:
    """The interval from 02:45 CEST ends at 02:00 CET, not 03:00 CET."""
    start = datetime(2026, 10, 25, 0, 45, tzinfo=UTC).astimezone(BERLIN)

    response = build_response_interval({"startsAt": start, "total": 0.1}, 1, {})

    assert response["ends_at"] == "2026-10-25T02:00:00+01:00"


@pytest.mark.unit
def test_price_window_segment_runs_through_the_repeated_hour() -> None:
    """02:30 CEST to 02:15 CET is one contiguous segment of four quarter hours, not two."""
    intervals = [
        {"startsAt": (WINDOW_START + timedelta(minutes=15 * i)).astimezone(BERLIN), "total": 0.1} for i in range(4)
    ]

    segments = group_intervals_into_segments(intervals)

    assert [segment["interval_count"] for segment in segments] == [4]


@pytest.mark.unit
def test_segment_forcing_counts_a_raw_period_on_its_side() -> None:
    """A raw period, whose intervals carry `interval_start`, belongs to the side holding its start times."""
    starts = [WINDOW_START + timedelta(minutes=15 * i) for i in range(4)]
    period = [{"interval_start": start.astimezone(BERLIN)} for start in starts]

    assert _period_belongs_to_side(period, set(starts))
