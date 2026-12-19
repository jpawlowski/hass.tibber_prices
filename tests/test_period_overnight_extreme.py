"""The overnight check against the previous day must not block a day's own cheapest or most expensive hours."""

from datetime import date, datetime, timedelta
from typing import cast
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest
from pytest_homeassistant.common import load_json_array_fixture

from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
from custom_components.tibber_prices.logic.period_handlers.period_building import (
    _filter_peak_superseded_periods,
    build_periods,
)
from custom_components.tibber_prices.logic.period_handlers.relaxation import calculate_periods_with_relaxation
from custom_components.tibber_prices.logic.period_handlers.types import TibberPricesPeriodConfig

TZ = ZoneInfo("Europe/Berlin")
TOMORROW = date(2026, 12, 20)


@pytest.fixture
def prices_2026_12_19_20() -> list[dict]:
    """Quarter-hour prices of 2026-12-19 and 2026-12-20 in Munich: the second day is 6 ct dearer, its cheapest hours are the night."""
    start = datetime(2026, 12, 19, tzinfo=TZ)
    return [
        {"startsAt": start + timedelta(minutes=15 * i), "total": cast("float", price) / 100, "level": "NORMAL"}
        for i, price in enumerate(load_json_array_fixture("prices_2026_12_19_20.json"))
    ]


def _best_price_periods(prices: list[dict]) -> list[tuple[str, str]]:
    """Run the best price calculation as configured on the reporting installation, on 2026-12-19 15:15."""
    config = TibberPricesPeriodConfig(
        reverse_sort=False,
        flex=0.15,
        min_distance_from_avg=5.0,
        min_period_length=60,
        level_filter="cheap",
        gap_count=1,
        extend_to_extreme=True,
        max_extension_intervals=3,
        geometric_extra_flex=0.05,
    )
    result = calculate_periods_with_relaxation(
        prices,
        config=config,
        enable_relaxation=True,
        min_periods=2,
        max_relaxation_attempts=11,
        should_show_callback=lambda _: True,
        time=TibberPricesTimeService(datetime(2026, 12, 19, 15, 15, tzinfo=TZ)),
        config_entry=Mock(),
    )
    return [
        (p["start"].strftime("%d %H:%M"), p["end"].strftime("%d %H:%M"))
        for p in result["periods"]
        if p["start"].date() == TOMORROW
    ]


@pytest.mark.unit
def test_cheapest_night_of_a_dearer_day_is_the_best_price_period(prices_2026_12_19_20: list[dict]) -> None:
    """Regression for 2026-12-20: the night held the day's minimum, yet the period started at 06:00 and ended on the rise."""
    periods = _best_price_periods(prices_2026_12_19_20)

    assert len(periods) == 1
    start, end = periods[0]
    assert start < "20 02:00"
    assert "20 05:00" < end <= "20 06:45"


def _night_day(*, day2_night_price: float, day2_evening_price: float) -> tuple[list[dict], dict]:
    """Two days of 12 quarter hours around midnight: day 1 cheap at 5 ct, day 2's night and evening as given."""
    day1, day2 = date(2025, 4, 25), date(2025, 4, 26)
    intervals = [
        {"startsAt": datetime(2025, 4, 26, 0, tzinfo=TZ) + timedelta(minutes=15 * i), "total": day2_night_price}
        for i in range(8)
    ]
    intervals.append({"startsAt": datetime(2025, 4, 26, 18, tzinfo=TZ), "total": day2_evening_price})
    intervals.append({"startsAt": datetime(2025, 4, 26, 18, 15, tzinfo=TZ), "total": 20.0})
    price_context = {
        "ref_prices": {day1: 5.0, day2: min(day2_night_price, day2_evening_price)},
        "avg_prices": {day1: 6.0, day2: 12.0},
        "flex": 0.20,
        "min_distance_from_avg": 5.0,
    }
    return intervals, price_context


@pytest.mark.unit
@pytest.mark.parametrize(
    ("night_price", "evening_price", "expected"),
    [
        pytest.param(8.0, 9.0, 1, id="minimum-in-the-night"),
        pytest.param(9.0, 8.0, 0, id="minimum-in-the-evening"),
    ],
)
def test_previous_day_check_is_skipped_only_for_the_day_minimum_in_the_night(
    night_price: float, evening_price: float, expected: int
) -> None:
    """Night prices that fail the previous day's flex form a period only when the night holds their own day's minimum."""
    intervals, price_context = _night_day(day2_night_price=night_price, day2_evening_price=evening_price)

    periods = build_periods(
        intervals,
        price_context,
        reverse_sort=False,
        time=TibberPricesTimeService(datetime(2025, 4, 25, 12, tzinfo=TZ)),
    )

    assert len([period for period in periods if period[0]["interval_hour"] < 6]) == expected


@pytest.mark.unit
def test_night_just_above_a_minimum_after_six_still_counts_as_the_days_valley(prices_2026_12_19_20: list[dict]) -> None:
    """Moving the day's minimum from 01:45 to 06:00, three hundredths of a cent lower, must not bring the bug back."""
    prices_2026_12_19_20[96 + 24]["total"] = 0.3660

    periods = _best_price_periods(prices_2026_12_19_20)

    assert len(periods) == 1
    assert periods[0][0] < "20 02:00"


@pytest.mark.unit
@pytest.mark.parametrize(
    ("night_price", "evening_price", "expected"),
    [
        pytest.param(18.0, 12.0, 1, id="maximum-in-the-night"),
        pytest.param(17.0, 18.0, 0, id="maximum-in-the-evening"),
    ],
)
def test_previous_day_check_is_skipped_for_the_day_maximum_in_the_night(
    night_price: float, evening_price: float, expected: int
) -> None:
    """The same rule holds for peak price: a night that holds the day's maximum is its own peak."""
    day1, day2 = date(2025, 4, 25), date(2025, 4, 26)
    intervals = [
        {"startsAt": datetime(2025, 4, 26, 0, tzinfo=TZ) + timedelta(minutes=15 * i), "total": night_price}
        for i in range(8)
    ]
    intervals.append({"startsAt": datetime(2025, 4, 26, 18, tzinfo=TZ), "total": evening_price})
    intervals.append({"startsAt": datetime(2025, 4, 26, 18, 15, tzinfo=TZ), "total": 4.0})
    price_context = {
        "ref_prices": {day1: 20.0, day2: max(night_price, evening_price)},
        "avg_prices": {day1: 15.0, day2: 10.0},
        "flex": 0.20,
        "min_distance_from_avg": 5.0,
    }

    periods = build_periods(
        intervals,
        price_context,
        reverse_sort=True,
        time=TibberPricesTimeService(datetime(2025, 4, 25, 12, tzinfo=TZ)),
    )

    assert len([period for period in periods if period[0]["interval_hour"] < 6]) == expected


@pytest.mark.unit
@pytest.mark.parametrize(
    ("day_price_max", "expected"),
    [
        pytest.param(0.31, 1, id="holds-the-days-highest-price"),
        pytest.param(0.35, 0, id="dearer-hours-later-that-day"),
    ],
)
def test_tomorrows_morning_peak_survives_supersession_only_as_the_days_peak(
    day_price_max: float, expected: int
) -> None:
    """A morning peak 25 % below today's evening peak is dropped, unless it is tomorrow's highest price."""
    today = datetime(2026, 12, 19, 21, tzinfo=TZ)
    tomorrow = datetime(2026, 12, 20, 7, tzinfo=TZ)
    today_peak = {"start": today, "end": today + timedelta(hours=2), "price_mean": 0.40}
    tomorrow_peak = {
        "start": tomorrow,
        "end": tomorrow + timedelta(hours=2),
        "price_mean": 0.30,
        "price_max": 0.31,
        "day_price_max": day_price_max,
    }

    kept = _filter_peak_superseded_periods([today_peak], [tomorrow_peak], [], 10.0)

    assert len([period for period in kept if period["start"].date() == TOMORROW]) == expected
