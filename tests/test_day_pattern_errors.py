"""Tests for how day pattern detection handles a day it cannot classify."""

from datetime import date, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from custom_components.tibber_prices.coordinator.period_handlers import day_pattern


@pytest.mark.parametrize("error", [ZeroDivisionError(), IndexError(), KeyError("total"), TypeError(), ValueError()])
def test_a_failing_day_gives_no_pattern(caplog: pytest.LogCaptureFixture, error: Exception) -> None:
    """Bad interval data for one day leaves that day without a pattern and the other days untouched."""
    time = MagicMock()
    time.now.return_value = datetime(2026, 3, 10, 12, 0)
    yesterday = [{"total": 0.2}] * day_pattern.MIN_DAY_INTERVALS
    today = [{"total": 0.3}] * day_pattern.MIN_DAY_INTERVALS

    def detect(intervals: list[dict[str, Any]], **_kwargs: Any) -> dict[str, Any]:
        if intervals is today:
            raise error
        return {"pattern": "flat"}

    with (
        patch.object(
            day_pattern,
            "split_intervals_by_day",
            return_value=({date(2026, 3, 9): yesterday, date(2026, 3, 10): today}, None),
        ),
        patch.object(day_pattern, "_detect_single_day_pattern", side_effect=detect),
    ):
        result = day_pattern.detect_day_patterns([], time=time)

    assert result == {"yesterday": {"pattern": "flat"}, "today": None, "tomorrow": None}
    assert "Day pattern detection failed for today" in caplog.text


def test_an_interval_without_start_time_does_not_shift_prices() -> None:
    """An interval without a start time is dropped from both prices and times, keeping them aligned."""
    time = MagicMock()
    time.get_interval_time.side_effect = lambda iv: iv.get("start")
    base = datetime(2026, 3, 10, 0, 0)
    prices = [0.40, 0.38, 0.35, 0.30, 0.22, 0.15, 0.10, 0.12, 0.20, 0.28, 0.34, 0.38, 0.40, 0.41, 0.42, 0.42]
    intervals = [{"start": base + timedelta(minutes=15 * i), "total": p} for i, p in enumerate(prices)]
    lowest = intervals[prices.index(min(prices))]["start"]

    result = day_pattern._detect_single_day_pattern([{"total": -5.0}, *intervals], time=time)  # noqa: SLF001 - One day in isolation

    assert result["pattern"] == day_pattern.DAY_PATTERN_VALLEY
    assert result["extreme_time"] == lowest
