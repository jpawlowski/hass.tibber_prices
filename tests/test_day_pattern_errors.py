"""Tests for how day pattern detection handles a day it cannot classify."""

from datetime import date, datetime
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
        patch(
            "custom_components.tibber_prices.coordinator.period_handlers.period_building.split_intervals_by_day",
            return_value=({date(2026, 3, 9): yesterday, date(2026, 3, 10): today}, None),
        ),
        patch.object(day_pattern, "_detect_single_day_pattern", side_effect=detect),
    ):
        result = day_pattern.detect_day_patterns([], time=time)

    assert result == {"yesterday": {"pattern": "flat"}, "today": None, "tomorrow": None}
    assert "Day pattern detection failed for today" in caplog.text
