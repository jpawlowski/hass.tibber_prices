"""Gap tolerance bridges intervals just outside flex inside a period."""

from datetime import datetime, timedelta
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest
from pytest_homeassistant.common import load_json_array_fixture

from custom_components.tibber_prices.coordinator.period_handlers.core import calculate_periods
from custom_components.tibber_prices.coordinator.period_handlers.relaxation import calculate_periods_with_relaxation
from custom_components.tibber_prices.coordinator.period_handlers.types import TibberPricesPeriodConfig
from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
from homeassistant.util import dt as dt_util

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


def _real_day() -> list[dict]:
    start = datetime(2026, 12, 6, tzinfo=TZ)
    prices = load_json_array_fixture("prices_2026_12_06.json")
    return [
        {"startsAt": start + timedelta(minutes=15 * i), "total": price / 100, "level": "NORMAL"}
        for i, price in enumerate(prices)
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
        pytest.param(33.0, 2, [("17:00", "19:00")], id="bridged"),
        pytest.param(33.0, 1, [("17:00", "18:00"), ("18:30", "19:00")], id="gap-longer-than-tolerance"),
        pytest.param(33.0, 0, [("17:00", "18:00"), ("18:30", "19:00")], id="tolerance-off"),
        pytest.param(20.5, 2, [("17:00", "18:00"), ("18:30", "19:00")], id="gap-below-min-distance"),
    ],
)
def test_flex_gap_inside_period(gap_price: float, gap_count: int, expected: list[tuple[str, str]]) -> None:
    """Intervals outside flex but above min_distance join the period up to gap_count in a row."""
    assert _periods(_peak_day(gap_price), gap_count) == expected


@pytest.mark.unit
def test_flex_gap_is_not_added_at_the_period_end() -> None:
    """A trailing interval outside flex never extends the period."""
    intervals = _peak_day(40.0)
    intervals[19 * 4]["total"] = 33.0

    assert _periods(intervals, 2) == [("17:00", "19:00")]


@pytest.mark.unit
@pytest.mark.freeze_time("2026-12-06 16:15:00+01:00")
def test_single_evening_peak_stays_one_period() -> None:
    """Regression for 2026-12-06: 19:30 lay 0.11 ct below the flex threshold and split the only peak in two."""
    mock_coordinator = Mock()
    time_service = TibberPricesTimeService(mock_coordinator)
    time_service.now = Mock(return_value=dt_util.parse_datetime("2026-12-06T16:15:00+01:00"))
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
        _real_day(),
        config=config,
        enable_relaxation=True,
        min_periods=2,
        max_relaxation_attempts=11,
        should_show_callback=lambda _: True,
        time=time_service,
        config_entry=mock_coordinator.config_entry,
    )

    periods = [(p["start"].strftime("%H:%M"), p["end"].strftime("%H:%M")) for p in result["periods"]]
    assert periods == [("16:30", "20:30")]
