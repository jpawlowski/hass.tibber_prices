"""Regression tests for period summary day statistics."""

from datetime import datetime, timedelta
import math
import random
import statistics
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
from custom_components.tibber_prices.logic.period_handlers import (
    TibberPricesPeriodConfig,
    calculate_periods_with_relaxation,
)
from custom_components.tibber_prices.logic.period_handlers.period_overlap import merge_adjacent_periods
from custom_components.tibber_prices.logic.period_handlers.period_statistics import (
    build_period_summary_dict,
    find_extreme_before_start,
)
from custom_components.tibber_prices.logic.period_handlers.shape_extension import extend_periods_for_shape
from custom_components.tibber_prices.logic.period_handlers.types import (
    EXTREME_BEFORE_START_LOOKBACK_HOURS,
    TibberPricesPeriodData,
    TibberPricesPeriodStatistics,
    TibberPricesThresholdConfig,
)


def _build_stats() -> TibberPricesPeriodStatistics:
    """Create minimal summary stats for period-summary tests."""
    return TibberPricesPeriodStatistics(
        aggregated_level="cheap",
        aggregated_rating="low",
        rating_difference_pct=-10.0,
        price_mean=-0.2,
        price_median=-0.2,
        price_min=-0.3,
        price_max=0.1,
        price_spread=0.4,
        volatility="moderate",
        coefficient_of_variation=12.3,
        period_price_diff=0.0,
        period_price_diff_pct=0.0,
    )


def _build_period_data(day: datetime) -> TibberPricesPeriodData:
    """Create minimal period timing data for summary tests."""
    return TibberPricesPeriodData(
        start_time=day.replace(hour=1),
        end_time=day.replace(hour=2),
        period_length=4,
        period_idx=1,
        total_periods=1,
    )


@pytest.mark.unit
class TestPeriodSummaryDayVolatility:
    """Validate day_volatility_percent semantics on extreme price days."""

    def test_day_volatility_uses_absolute_average_for_negative_price_days(self) -> None:
        """Negative-average days should still report meaningful volatility percentage."""
        day = datetime(2025, 11, 22)
        summary = build_period_summary_dict(
            _build_period_data(day),
            _build_stats(),
            reverse_sort=False,
            price_context={
                "intervals_by_day": {
                    day.date(): [
                        {"total": -0.30},
                        {"total": -0.10},
                        {"total": 0.10},
                    ]
                },
                "avg_prices": {day.date(): -0.10},
            },
        )

        assert summary["day_volatility_percent"] == 400.0
        assert summary["day_price_min"] == -0.3
        assert summary["day_price_max"] == 0.1
        assert summary["day_price_span"] == 0.4

    def test_day_volatility_is_none_when_day_average_is_zero(self) -> None:
        """Zero-average days should avoid reporting a misleading 0% volatility."""
        day = datetime(2025, 11, 23)
        summary = build_period_summary_dict(
            _build_period_data(day),
            _build_stats(),
            reverse_sort=False,
            price_context={
                "intervals_by_day": {
                    day.date(): [
                        {"total": -0.20},
                        {"total": 0.20},
                    ]
                },
                "avg_prices": {day.date(): 0.0},
            },
        )

        assert summary["day_volatility_percent"] is None
        assert summary["day_price_min"] == -0.2
        assert summary["day_price_max"] == 0.2
        assert summary["day_price_span"] == 0.4


def _prices_before_start(prices: list[float]) -> list[dict]:
    """Quarter-hour prices ending at 01:00, so the last one starts at 00:45."""
    first = _TZ_START - timedelta(minutes=15 * len(prices))
    return [
        {"startsAt": (first + timedelta(minutes=15 * i)).isoformat(), "total": price} for i, price in enumerate(prices)
    ]


_TZ_START = datetime(2026, 12, 20, 1, 0, tzinfo=ZoneInfo("Europe/Berlin"))
_TIME = TibberPricesTimeService(reference_time=_TZ_START)


@pytest.mark.unit
class TestExtremeBeforeStart:
    """A cheaper (or pricier) interval just before a period is reported, never one inside it."""

    def test_cheaper_interval_before_a_best_price_period(self) -> None:
        """The cheapest earlier interval is named when it beats the period's lowest price."""
        prices = _prices_before_start([0.30, 0.20, 0.25, 0.28])
        found = find_extreme_before_start(prices, _TZ_START, 0.22, reverse_sort=False, time=_TIME)
        assert found == {"start": _TZ_START - timedelta(minutes=45), "price": 0.20}

    def test_nothing_when_the_period_holds_the_lowest_price(self) -> None:
        """No hint is given when nothing before the start is cheaper than the period."""
        prices = _prices_before_start([0.30, 0.25, 0.25, 0.28])
        assert find_extreme_before_start(prices, _TZ_START, 0.22, reverse_sort=False, time=_TIME) is None

    def test_equal_price_is_not_better(self) -> None:
        """A tie is no reason to mention an interval."""
        prices = _prices_before_start([0.22, 0.30])
        assert find_extreme_before_start(prices, _TZ_START, 0.22, reverse_sort=False, time=_TIME) is None

    def test_pricier_interval_before_a_peak_price_period(self) -> None:
        """For peak price the pricier interval counts, against the period's highest price."""
        prices = _prices_before_start([0.30, 0.45, 0.35])
        found = find_extreme_before_start(prices, _TZ_START, 0.40, reverse_sort=True, time=_TIME)
        assert found == {"start": _TZ_START - timedelta(minutes=30), "price": 0.45}

    def test_window_is_limited_to_the_lookback_hours(self) -> None:
        """An interval older than the lookback window is ignored."""
        old = _TZ_START - timedelta(hours=EXTREME_BEFORE_START_LOOKBACK_HOURS, minutes=15)
        prices = [{"startsAt": old.isoformat(), "total": 0.05}, *_prices_before_start([0.30])]
        assert find_extreme_before_start(prices, _TZ_START, 0.22, reverse_sort=False, time=_TIME) is None

    def test_intervals_from_the_period_start_on_are_ignored(self) -> None:
        """Only intervals before the start count; those from the start on belong to the period or later."""
        prices = [{"startsAt": _TZ_START.isoformat(), "total": 0.05}, *_prices_before_start([0.30])]
        assert find_extreme_before_start(prices, _TZ_START, 0.22, reverse_sort=False, time=_TIME) is None


@pytest.mark.unit
def test_day_price_avg_is_part_of_the_summary() -> None:
    """The day's mean price sits next to its minimum and maximum."""
    day = datetime(2025, 11, 22)
    summary = build_period_summary_dict(
        _build_period_data(day),
        _build_stats(),
        reverse_sort=False,
        price_context={
            "intervals_by_day": {day.date(): [{"total": 0.10}, {"total": 0.30}]},
            "avg_prices": {day.date(): 0.2},
        },
    )
    assert summary["day_price_avg"] == 0.2


@pytest.mark.unit
def test_lookback_counts_real_hours_when_the_clocks_change() -> None:
    """Six hours before a start are six real hours, also in the night the clocks go back."""
    tz = ZoneInfo("Europe/Berlin")
    start = datetime(2026, 10, 25, 5, 0, tzinfo=tz)
    seven_hours_before = {"startsAt": "2026-10-24T23:00:00+02:00", "total": 0.05}
    six_hours_before = {"startsAt": "2026-10-25T00:00:00+02:00", "total": 0.10}

    found = find_extreme_before_start(
        [seven_hours_before, six_hours_before], start, 0.22, reverse_sort=False, time=_TIME
    )

    assert found == {"start": datetime(2026, 10, 25, 0, 0, tzinfo=tz), "price": 0.10}


def _random_three_days(rng: random.Random) -> list[dict]:
    """Quarter-hour prices from 21 to 23 November 2026 with a daily wave and noise."""
    first = datetime(2026, 11, 21, tzinfo=ZoneInfo("Europe/Berlin"))
    level, phase, prices = 0.3, rng.random(), []
    for i in range(3 * 96):
        level += rng.gauss(0, 0.006)
        prices.append(round(max(0.01, level + 0.1 * math.sin((i / 96 + phase) * 2 * math.pi)), 4))
    result = []
    for i, price in enumerate(prices):
        average = statistics.fmean(prices[max(0, i - 96) : i + 1])
        ratio = price / average
        result.append(
            {
                "startsAt": first + timedelta(minutes=15 * i),
                "total": price,
                "level": "VERY_CHEAP" if ratio < 0.6 else "CHEAP" if ratio < 0.9 else "NORMAL",
                "rating_level": "LOW" if ratio < 0.9 else "HIGH" if ratio > 1.1 else "NORMAL",
                "difference": (ratio - 1) * 100,
                "trailing_avg_24h": average,
            }
        )
    return result


@pytest.mark.unit
@pytest.mark.parametrize("reverse_sort", [False, True], ids=["best", "peak"])
def test_the_hint_belongs_to_the_final_period(reverse_sort: bool) -> None:
    """Extending, bridging midnight and merging move a period; the hint must fit where it ends up."""
    rng = random.Random(1)
    time = TibberPricesTimeService(reference_time=datetime(2026, 11, 22, 12, 0, tzinfo=ZoneInfo("Europe/Berlin")))
    config = TibberPricesPeriodConfig(
        reverse_sort=reverse_sort,
        flex=0.15,
        min_distance_from_avg=5.0,
        min_period_length=60,
        gap_count=2,
        extend_to_extreme=True,
        max_extension_intervals=4,
    )
    hints = 0
    for _ in range(30):
        prices = _random_three_days(rng)
        periods = calculate_periods_with_relaxation(
            prices,
            config=config,
            enable_relaxation=True,
            min_periods=2,
            max_relaxation_attempts=8,
            should_show_callback=lambda _: True,
            time=time,
            config_entry=Mock(options={}),
        )["periods"]
        for period in periods:
            inside = [p["total"] for p in prices if period["start"] <= p["startsAt"] < period["end"]]
            own_extreme = max(inside) if reverse_sort else min(inside)
            expected = find_extreme_before_start(
                prices, period["start"], own_extreme, reverse_sort=reverse_sort, time=time
            )
            assert period.get("better_before_start") == expected
            day = [p["total"] for p in prices if p["startsAt"].date() == period["start"].date()]
            assert period["day_price_min"] == min(day)
            assert period["day_price_max"] == max(day)
            assert period["day_price_avg"] == pytest.approx(statistics.fmean(day), abs=0.0001)
            hints += expected is not None
    assert hints


_MIDNIGHT = datetime(2026, 11, 22, tzinfo=ZoneInfo("Europe/Berlin"))
_DAY_FIELDS = {
    "day_volatility_percent": 80.0,
    "day_price_min": 0.1,
    "day_price_max": 0.3,
    "day_price_span": 0.2,
    "day_price_avg": 0.25,
}


@pytest.mark.unit
def test_a_period_extended_to_the_day_before_shows_that_day() -> None:
    """The day fields describe the day the period starts on after the extension, not before it."""
    prices = [
        {"startsAt": start, "total": price, "level": "VERY_CHEAP", "rating_level": "LOW", "difference": -20.0}
        for start, price in [(_MIDNIGHT - timedelta(minutes=15), 0.1), (_MIDNIGHT, 0.5)]
    ]
    evening, morning = (_MIDNIGHT - timedelta(days=1)).date(), _MIDNIGHT.date()
    period = {
        "start": _MIDNIGHT,
        "end": _MIDNIGHT + timedelta(minutes=15),
        "price_min": 0.5,
        "price_max": 0.5,
        "price_mean": 0.5,
        "period_interval_count": 1,
        "day_price_avg": 0.6,
    }

    [extended] = extend_periods_for_shape(
        [period],
        prices,
        {
            "ref_prices": {evening: 0.1, morning: 0.5},
            "avg_prices": {evening: 0.25, morning: 0.6},
            "intervals_by_day": {evening: [{"total": 0.1}, {"total": 0.3}], morning: [{"total": 0.5}, {"total": 0.7}]},
        },
        reverse_sort=False,
        max_extension_intervals=4,
        thresholds=TibberPricesThresholdConfig(
            threshold_low=-10.0,
            threshold_high=10.0,
            threshold_volatility_moderate=15.0,
            threshold_volatility_high=30.0,
            threshold_volatility_very_high=50.0,
            reverse_sort=False,
        ),
        time=TibberPricesTimeService(reference_time=_MIDNIGHT),
    )

    assert extended["start"] == _MIDNIGHT - timedelta(minutes=15)
    assert {key: extended[key] for key in _DAY_FIELDS} == _DAY_FIELDS


@pytest.mark.unit
@pytest.mark.parametrize("earlier_first", [True, False])
def test_merged_summaries_show_the_day_of_the_earlier_start(earlier_first: bool) -> None:
    """Whichever part comes first in the call, the merged period describes the day it starts on."""
    earlier = {"start": _MIDNIGHT - timedelta(hours=1), "end": _MIDNIGHT, **_DAY_FIELDS}
    later = {"start": _MIDNIGHT, "end": _MIDNIGHT + timedelta(hours=1), **dict.fromkeys(_DAY_FIELDS, 9.9)}
    parts = (earlier, later) if earlier_first else (later, earlier)

    merged = merge_adjacent_periods(*parts)

    assert {key: merged[key] for key in _DAY_FIELDS} == _DAY_FIELDS
