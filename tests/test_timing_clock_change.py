"""
Tests for the timing sensors in the nights the clocks change.

Python subtracts and compares two times of one zone by the clock on the wall, which is an hour
off across the change. The cases are written in UTC, so the repeated hour is unambiguous.
"""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
from custom_components.tibber_prices.sensor.calculators.metadata import TibberPricesMetadataCalculator
from custom_components.tibber_prices.sensor.calculators.timing import TibberPricesTimingCalculator

TZ = ZoneInfo("Europe/Berlin")


def _autumn(hour: int, minute: int = 0, second: int = 0) -> datetime:
    """Return a UTC time of 2026-10-25 in Berlin; 00:00 is the first 02:00, 01:00 the second."""
    return datetime(2026, 10, 25, hour, minute, second, tzinfo=UTC).astimezone(TZ)


AUTUMN_0100 = datetime(2026, 10, 24, 23, 0, tzinfo=UTC).astimezone(TZ)
AUTUMN_0400 = _autumn(3)
SPRING_0100 = datetime(2026, 3, 29, 0, 0, tzinfo=UTC).astimezone(TZ)
SPRING_0400 = datetime(2026, 3, 29, 2, 0, tzinfo=UTC).astimezone(TZ)
SPRING_0330 = datetime(2026, 3, 29, 1, 30, tzinfo=UTC).astimezone(TZ)


def _period_value(value_type: str, now: datetime, *periods: tuple[datetime, datetime]) -> Any:
    """Return a timing value of the best price periods."""
    coordinator = Mock()
    coordinator.data = {
        "priceInfo": [{}],
        "pricePeriods": {"best_price": {"periods": [{"start": start, "end": end} for start, end in periods]}},
    }
    coordinator.time = TibberPricesTimeService(reference_time=now)
    return TibberPricesTimingCalculator(coordinator).get_period_timing_value(
        period_type="best_price", value_type=value_type
    )


def _phase_value(value_type: str, now: datetime, start: datetime, end: datetime) -> Any:
    """Return a timing value of a price phase."""
    coordinator = Mock()
    segment = {"type": "flat", "start": start.isoformat(), "end": end.isoformat()}
    coordinator.data = {"dayPatterns": {"today": {"segments": [segment]}}}
    coordinator.time = TibberPricesTimeService(reference_time=now)
    return TibberPricesMetadataCalculator(coordinator).get_price_phase_timing_value(value_type)


DURATIONS = [
    pytest.param(AUTUMN_0100, AUTUMN_0400, 240, id="clocks-go-back"),
    pytest.param(SPRING_0100, SPRING_0400, 120, id="clocks-go-forward"),
]
PROGRESS = [
    pytest.param(AUTUMN_0100, AUTUMN_0400, _autumn(0, 30), 37.5, id="first-0230"),
    pytest.param(AUTUMN_0100, AUTUMN_0400, _autumn(1, 30), 62.5, id="second-0230"),
    pytest.param(SPRING_0100, SPRING_0400, SPRING_0330, 75, id="clocks-go-forward"),
]


@pytest.mark.unit
@pytest.mark.parametrize(("start", "end", "minutes"), DURATIONS)
def test_period_duration_is_real_time(start: datetime, end: datetime, minutes: int) -> None:
    """A period lasts as long as it really does, not as the clock on the wall says."""
    assert _period_value("period_duration", start, (start, end)) == minutes


@pytest.mark.unit
@pytest.mark.parametrize(("start", "end", "now", "progress"), PROGRESS)
def test_period_progress_is_real_time(start: datetime, end: datetime, now: datetime, progress: float) -> None:
    """The progress grows evenly through the change."""
    assert _period_value("progress", now, (start, end)) == progress


@pytest.mark.unit
@pytest.mark.parametrize(
    ("now", "progress"),
    [
        pytest.param(_autumn(0, 15, 30), 100, id="half-a-minute-after"),
        pytest.param(_autumn(1, 15), 0, id="an-hour-after"),
        pytest.param(_autumn(1, 15, 30), 0, id="an-hour-and-a-half-minute-after"),
    ],
)
def test_finished_period_shows_100_percent_once(now: datetime, progress: int) -> None:
    """A period that ends at the first 02:15 is not finished again at the second one."""
    assert _period_value("progress", now, (AUTUMN_0100, _autumn(0, 15))) == progress


@pytest.mark.unit
def test_last_finished_period_is_the_latest_in_real_time() -> None:
    """The period that ends at the second 02:15 is later than the one that ends at the first 02:45."""
    periods = [(AUTUMN_0100, _autumn(0, 45)), (_autumn(1), _autumn(1, 15))]

    assert _period_value("progress", _autumn(1, 15, 30), *periods) == 100


@pytest.mark.unit
def test_next_period_is_the_earliest_in_real_time() -> None:
    """The period that starts at the first 02:45 comes before the one that starts at the second 02:15."""
    periods = [(_autumn(0, 45), _autumn(1)), (_autumn(1, 15), _autumn(2))]

    assert _period_value("next_in_minutes", _autumn(0), *periods) == 45


@pytest.mark.unit
@pytest.mark.parametrize(("start", "end", "minutes"), DURATIONS)
def test_phase_duration_is_real_time(start: datetime, end: datetime, minutes: int) -> None:
    """A price phase lasts as long as it really does."""
    assert _phase_value("duration", start, start, end) == minutes


@pytest.mark.unit
@pytest.mark.parametrize(("start", "end", "now", "progress"), PROGRESS)
def test_phase_progress_is_real_time(start: datetime, end: datetime, now: datetime, progress: float) -> None:
    """The progress of a price phase grows evenly through the change."""
    assert _phase_value("progress", now, start, end) == progress
