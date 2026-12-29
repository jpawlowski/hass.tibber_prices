"""
Tests for the "next start time" and "next in minutes" period sensors.

While a period runs, both point at the first period that starts after it.
"""

from datetime import datetime
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
from custom_components.tibber_prices.sensor.calculators.timing import TibberPricesTimingCalculator

TZ = ZoneInfo("Europe/Berlin")

MORNING = (7, 9)
EVENING = (17, 19)
NIGHT = (21, 22)


def _at(hour: int, minute: int = 0) -> datetime:
    """Return a time on the test day."""
    return datetime(2026, 10, 14, hour, minute, tzinfo=TZ)


def _calculator(period_type: str, now: datetime, hours: list[tuple[int, int]]) -> TibberPricesTimingCalculator:
    """Create a calculator that sees periods with the given start and end hours."""
    periods = [{"start": _at(start), "end": _at(end)} for start, end in hours]
    coordinator = Mock()
    coordinator.data = {"priceInfo": [{}], "pricePeriods": {period_type: {"periods": periods}}}
    coordinator.time = TibberPricesTimeService(reference_time=now)
    return TibberPricesTimingCalculator(coordinator)


@pytest.mark.unit
@pytest.mark.parametrize("period_type", ["best_price", "peak_price"])
@pytest.mark.parametrize(
    ("now", "hours", "expected_start", "expected_minutes"),
    [
        pytest.param(_at(7, 30), [MORNING, EVENING, NIGHT], _at(17), 570, id="running-two-later"),
        pytest.param(_at(7, 30), [NIGHT, EVENING, MORNING], _at(17), 570, id="running-two-later-unsorted"),
        pytest.param(_at(7), [MORNING, EVENING, NIGHT], _at(17), 600, id="start-minute-two-later"),
        pytest.param(_at(7), [MORNING, EVENING], _at(17), 600, id="start-minute-one-later"),
        pytest.param(_at(7), [MORNING], None, None, id="start-minute-none-later"),
        pytest.param(_at(7, 30), [MORNING, EVENING], _at(17), 570, id="running-one-later"),
        pytest.param(_at(7, 30), [MORNING], None, None, id="running-none-later"),
        pytest.param(_at(7), [MORNING, (9, 11)], _at(9), 120, id="adjacent-period-follows"),
        pytest.param(_at(12), [MORNING, EVENING, NIGHT], _at(17), 300, id="none-running-two-later"),
        pytest.param(_at(23), [MORNING, EVENING, NIGHT], None, None, id="none-running-none-later"),
    ],
)
def test_next_period_is_the_first_one_after_the_running_one(
    period_type: str,
    now: datetime,
    hours: list[tuple[int, int]],
    expected_start: datetime | None,
    expected_minutes: int | None,
) -> None:
    """The next period is the first that starts from now on and is not the running one."""
    calculator = _calculator(period_type, now, hours)

    start = calculator.get_period_timing_value(period_type=period_type, value_type="next_start_time")
    minutes = calculator.get_period_timing_value(period_type=period_type, value_type="next_in_minutes")

    assert start == expected_start
    assert minutes == expected_minutes


@pytest.mark.unit
@pytest.mark.parametrize("now", [_at(7), _at(7, 30)])
def test_end_time_and_duration_stay_with_the_running_period(now: datetime) -> None:
    """End time and duration describe the running period, also in its start minute."""
    calculator = _calculator("best_price", now, [MORNING, (17, 18)])

    assert calculator.get_period_timing_value(period_type="best_price", value_type="end_time") == _at(9)
    assert calculator.get_period_timing_value(period_type="best_price", value_type="period_duration") == 120


@pytest.mark.unit
@pytest.mark.parametrize("period_type", ["best_price", "peak_price"])
def test_next_period_is_unknown_without_any_period(period_type: str) -> None:
    """Without any period nothing is about to start; only what is left of a running one is 0."""
    calculator = _calculator(period_type, _at(12), [])

    values = {
        value_type: calculator.get_period_timing_value(period_type=period_type, value_type=value_type)
        for value_type in ("next_in_minutes", "next_start_time", "remaining_minutes", "progress")
    }

    assert values == {"next_in_minutes": None, "next_start_time": None, "remaining_minutes": 0, "progress": 0}
