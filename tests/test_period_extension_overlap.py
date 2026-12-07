"""Shape extension never leaves periods that overlap each other."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.coordinator.period_handlers.core import calculate_periods
from custom_components.tibber_prices.coordinator.period_handlers.types import TibberPricesPeriodConfig
from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService

TZ = ZoneInfo("Europe/Berlin")
BASE = datetime(2025, 4, 25, tzinfo=TZ)


def _two_peaks(gap_price: float) -> list[dict]:
    """Peaks 17:00-17:30 and 18:00-18:30 at 40, joined by two very expensive intervals at gap_price."""
    prices = {(17, 0): 40.0, (17, 15): 40.0, (17, 30): gap_price, (17, 45): gap_price, (18, 0): 40.0, (18, 15): 40.0}
    return [
        {
            "startsAt": BASE.replace(hour=h, minute=m),
            "total": prices.get((h, m), 20.0),
            "level": "VERY_EXPENSIVE" if (h, m) in prices else "NORMAL",
        }
        for h in range(24)
        for m in (0, 15, 30, 45)
    ]


def _periods(intervals: list[dict]) -> list[tuple[str, str]]:
    config = TibberPricesPeriodConfig(
        reverse_sort=True,
        flex=0.20,
        min_distance_from_avg=5.0,
        min_period_length=30,
        extend_to_extreme=True,
        max_extension_intervals=3,
    )
    result = calculate_periods(intervals, config=config, time=TibberPricesTimeService(BASE.replace(hour=12)))
    return [(p["start"].strftime("%H:%M"), p["end"].strftime("%H:%M")) for p in result["periods"]]


@pytest.mark.unit
@pytest.mark.parametrize(
    ("gap_price", "expected"),
    [
        pytest.param(30.0, [("17:00", "18:30")], id="merged"),
        pytest.param(10.0, [("17:00", "18:00"), ("18:00", "18:30")], id="quality-gate-cuts-at-neighbour"),
    ],
)
def test_extended_periods_do_not_overlap(gap_price: float, expected: list[tuple[str, str]]) -> None:
    """Regression for 2026-12-03: each extension reached into its neighbour and three peaks overlapped."""
    assert _periods(_two_peaks(gap_price)) == expected
