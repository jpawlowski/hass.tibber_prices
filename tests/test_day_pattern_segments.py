"""Segment boundaries of the day pattern."""

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
from custom_components.tibber_prices.logic.period_handlers.day_pattern import _detect_segments, detect_day_patterns

DAY = datetime(2026, 10, 16, tzinfo=UTC)
TIMES = [DAY + timedelta(minutes=15 * i) for i in range(96)]
# Rising to 18:15, falling after it
PRICES = [float(i) if i <= 73 else float(146 - i) for i in range(96)]


@pytest.mark.unit
def test_last_segment_lasts_until_midnight() -> None:
    """Nothing takes over after 23:45, so the last segment ends at midnight, not at 23:45."""
    segments = _detect_segments([{"idx": 73}], PRICES, TIMES)

    assert [(s["type"], s["start"], s["end"]) for s in segments] == [
        ("rising", TIMES[0].isoformat(), TIMES[73].isoformat()),
        ("falling", TIMES[73].isoformat(), (DAY + timedelta(days=1)).isoformat()),
    ]


def _detect_today(prices: list[float]) -> dict:
    """Return the detected pattern of a day with these quarter-hourly prices."""
    intervals = [{"startsAt": start, "total": price} for start, price in zip(TIMES, prices, strict=True)]
    time = TibberPricesTimeService(reference_time=DAY + timedelta(hours=12), home_timezone=UTC)
    today = detect_day_patterns(intervals, time=time)["today"]
    assert today is not None
    return today


@pytest.mark.unit
@pytest.mark.parametrize("price", [0.25, 0.1, 0.3, 0.2937, -0.25, -0.1, 0.0])
def test_constant_day_is_one_flat_segment(price: float) -> None:
    """A day with one price has no turning points, whatever rounding the smoothing adds to it."""
    today = _detect_today([price] * 96)

    assert today["pattern"] == "flat"
    assert today["segments"] == [
        {
            "type": "flat",
            "start": DAY.isoformat(),
            "end": (DAY + timedelta(days=1)).isoformat(),
            "price_min": price,
            "price_max": price,
            "price_mean": price,
        }
    ]


@pytest.mark.unit
def test_varying_day_keeps_its_phases() -> None:
    """A day with a price curve is still split at its turning point, and each side keeps its direction."""
    prices = [0.40 - 0.01 * i for i in range(32)] + [0.09] * 32 + [0.09 + 0.01 * i for i in range(32)]

    assert [segment["type"] for segment in _detect_today(prices)["segments"]] == ["falling", "rising"]
