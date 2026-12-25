"""A period counts towards min_periods on the day it starts, not on the day it runs into."""

from datetime import datetime, timedelta
from typing import cast
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest
from pytest_homeassistant.common import load_json_array_fixture

from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
from custom_components.tibber_prices.logic.period_handlers.relaxation import calculate_periods_with_relaxation
from custom_components.tibber_prices.logic.period_handlers.types import TibberPricesPeriodConfig

TZ = ZoneInfo("Europe/Berlin")


@pytest.mark.unit
def test_evening_period_ending_at_midnight_does_not_satisfy_the_next_day() -> None:
    """Regression for 2026-10-14: the period 23:00-00:00 counted for the 14th and stopped its relaxation at one period."""
    start = datetime(2026, 10, 12, tzinfo=TZ)
    prices = [
        {"startsAt": start + timedelta(minutes=15 * i), "total": cast("float", price) / 100, "level": "NORMAL"}
        for i, price in enumerate(load_json_array_fixture("prices_2026_10_12_14.json"))
    ]
    config = TibberPricesPeriodConfig(
        reverse_sort=False,
        flex=0.15,
        min_distance_from_avg=5.0,
        min_period_length=60,
        level_filter="any",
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
        time=TibberPricesTimeService(datetime(2026, 10, 13, 15, 15, tzinfo=TZ)),
        config_entry=Mock(),
    )

    starts_on_the_14th = [
        (p["start"].strftime("%H:%M"), p["end"].strftime("%H:%M"))
        for p in result["periods"]
        if p["start"].date() == datetime(2026, 10, 14).date()
    ]
    assert starts_on_the_14th == [("02:30", "04:30"), ("13:15", "14:30")]
