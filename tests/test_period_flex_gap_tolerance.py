"""Gap tolerance bridges intervals just outside flex inside a period."""

from datetime import date, datetime, timedelta
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.coordinator.period_handlers.core import calculate_periods
from custom_components.tibber_prices.coordinator.period_handlers.period_building import build_periods
from custom_components.tibber_prices.coordinator.period_handlers.period_statistics import (
    _add_interval_flag_counts,
    _strip_geo_from_edges,
)
from custom_components.tibber_prices.coordinator.period_handlers.relaxation import calculate_periods_with_relaxation
from custom_components.tibber_prices.coordinator.period_handlers.types import TibberPricesPeriodConfig
from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService

TZ = ZoneInfo("Europe/Berlin")
BASE = datetime(2025, 4, 25, tzinfo=TZ)


def _peak_day(gap_price: float) -> list[dict]:
    """Flat day with an evening peak 17:00-19:00 whose 18:00 and 18:15 intervals drop to gap_price."""
    prices = {(h, m): 40.0 for h in (17, 18) for m in (0, 15, 30, 45)}
    prices[18, 0] = prices[18, 15] = gap_price
    return [
        {
            "startsAt": BASE.replace(hour=h, minute=m),
            "total": prices.get((h, m), 20.0),
            "level": "NORMAL",
        }
        for h in range(24)
        for m in (0, 15, 30, 45)
    ]


def _periods(intervals: list[dict], gap_count: int) -> list[tuple[str, str]]:
    config = TibberPricesPeriodConfig(
        reverse_sort=True, flex=0.20, min_distance_from_avg=5.0, min_period_length=30, gap_count=gap_count
    )
    result = calculate_periods(intervals, config=config, time=TibberPricesTimeService(BASE.replace(hour=12)))
    return [(p["start"].strftime("%H:%M"), p["end"].strftime("%H:%M")) for p in result["periods"]]


@pytest.mark.unit
@pytest.mark.parametrize(
    ("gap_price", "gap_count", "expected"),
    [
        pytest.param(36.0, 2, [("17:00", "19:00")], id="bridged"),
        pytest.param(36.0, 1, [("17:00", "18:00"), ("18:30", "19:00")], id="gap-longer-than-tolerance"),
        pytest.param(36.0, 0, [("17:00", "18:00"), ("18:30", "19:00")], id="tolerance-off"),
        pytest.param(33.0, 2, [("17:00", "18:00"), ("18:30", "19:00")], id="more-than-one-step-outside-flex"),
        pytest.param(20.5, 2, [("17:00", "18:00"), ("18:30", "19:00")], id="gap-below-min-distance"),
    ],
)
def test_flex_gap_inside_period(gap_price: float, gap_count: int, expected: list[tuple[str, str]]) -> None:
    """Intervals one relaxation step outside flex join the period, up to gap_count in a row."""
    assert _periods(_peak_day(gap_price), gap_count) == expected


@pytest.mark.unit
def test_flex_gap_is_not_added_at_the_period_end() -> None:
    """A trailing interval outside flex never extends the period."""
    intervals = _peak_day(40.0)
    intervals[19 * 4]["total"] = 36.0

    assert _periods(intervals, 2) == [("17:00", "19:00")]


@pytest.mark.unit
def test_single_evening_peak_stays_one_period(prices_2026_12_06: list[dict]) -> None:
    """Regression for 2026-12-06: 19:30 lay 0.11 ct below the flex threshold and split the only peak in two."""
    config = TibberPricesPeriodConfig(
        reverse_sort=True,
        flex=0.20,
        min_distance_from_avg=5.0,
        min_period_length=30,
        level_filter="expensive",
        gap_count=1,
        extend_to_extreme=True,
        max_extension_intervals=3,
        geometric_extra_flex=0.05,
    )

    result = calculate_periods_with_relaxation(
        prices_2026_12_06,
        config=config,
        enable_relaxation=True,
        min_periods=2,
        max_relaxation_attempts=11,
        should_show_callback=lambda _: True,
        time=TibberPricesTimeService(datetime(2026, 12, 6, 16, 15, tzinfo=TZ)),
        config_entry=Mock(),
    )

    periods = [(p["start"].strftime("%H:%M"), p["end"].strftime("%H:%M")) for p in result["periods"]]
    assert periods == [("16:30", "20:30")]


@pytest.mark.unit
@pytest.mark.parametrize(
    ("prev_day_avg", "expected"), [(20.0, 1), (30.0, 2)], ids=["in-flex-for-both-days", "artifact"]
)
def test_midnight_boundary_artifact_is_not_bridged(prev_day_avg: float, expected: int) -> None:
    """An overnight interval rejected against the previous day stays a hard break, not a flex gap."""
    day1, day2 = date(2025, 4, 25), date(2025, 4, 26)
    night = [60.0, 60.0, 60.0, 60.0, 53.0, 60.0, 60.0, 60.0]
    intervals = [
        {"startsAt": datetime(2025, 4, 26, 1, tzinfo=TZ) + timedelta(minutes=15 * i), "total": price}
        for i, price in enumerate(night)
    ]
    price_context = {
        "ref_prices": {day1: 60.0, day2: 60.0},
        "avg_prices": {day1: prev_day_avg, day2: 23.3},
        "flex": 0.20,
        "min_distance_from_avg": 5.0,
    }

    periods = build_periods(
        intervals,
        price_context,
        reverse_sort=True,
        gap_count=1,
        time=TibberPricesTimeService(datetime(2025, 4, 25, 12, tzinfo=TZ)),
    )

    assert len(periods) == expected


@pytest.mark.unit
def test_geo_edge_stripping_leaves_no_flex_gap_at_the_edge() -> None:
    """Stripping geo-bonus edges never leaves a flex gap as the new period boundary."""
    period = [
        {"geometric_bonus_applied": True},
        {"is_flex_gap": True},
        {"price": 1.0},
        {"is_flex_gap": True},
        {"price": 2.0},
        {"is_flex_gap": True},
        {"geometric_bonus_applied": True},
    ]

    assert _strip_geo_from_edges(period) == period[2:5]


def _build(prices: list[float], *, levels: list[str] | None = None, level_filter: str | None = None) -> list[int]:
    """Build peak periods for one day (max 40, avg 20) and return the length of each."""
    intervals = [
        {
            "startsAt": datetime(2025, 4, 25, 17, tzinfo=TZ) + timedelta(minutes=15 * i),
            "total": price,
            "level": levels[i] if levels else "NORMAL",
        }
        for i, price in enumerate(prices)
    ]
    price_context = {
        "ref_prices": {date(2025, 4, 25): 40.0},
        "avg_prices": {date(2025, 4, 25): 20.0},
        "flex": 0.20,
        "min_distance_from_avg": 5.0,
    }
    periods = build_periods(
        intervals,
        price_context,
        reverse_sort=True,
        level_filter=level_filter,
        gap_count=1,
        time=TibberPricesTimeService(datetime(2025, 4, 25, 12, tzinfo=TZ)),
    )
    return [len(period) for period in periods]


@pytest.mark.unit
@pytest.mark.parametrize(
    ("prices", "expected"),
    [
        pytest.param([40.0, 40.0, 35.5, 40.0, 40.0], [5], id="gap-after-two-qualifying"),
        pytest.param([40.0, 35.5, 40.0, 35.5, 40.0], [1, 1, 1], id="alternating-is-not-bridged"),
    ],
)
def test_flex_gap_needs_a_qualifying_run_before_it(prices: list[float], expected: list[int]) -> None:
    """A flex gap starts only after FLEX_GAP_MIN_QUALIFYING_RUN qualifying intervals in a row."""
    assert _build(prices) == expected


@pytest.mark.unit
def test_level_gap_does_not_open_a_period() -> None:
    """A NORMAL interval before the first EXPENSIVE one is not part of an expensive-filtered period."""
    levels = ["NORMAL", "EXPENSIVE", "EXPENSIVE", "NORMAL", "EXPENSIVE"]

    assert _build([40.0] * 5, levels=levels, level_filter="expensive") == [4]


@pytest.mark.unit
def test_flex_gaps_are_counted_in_the_summary() -> None:
    """The period summary reports how many intervals joined as flex gaps."""
    summary: dict = {}

    _add_interval_flag_counts(summary, [{"is_flex_gap": True}, {"price": 1.0}, {"is_flex_gap": True}])

    assert summary == {"period_interval_flex_gap_count": 2}
