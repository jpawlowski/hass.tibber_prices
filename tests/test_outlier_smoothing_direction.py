"""Outlier smoothing only works against the period's direction."""

from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest
from pytest_homeassistant.common import load_json_array_fixture

from custom_components.tibber_prices.coordinator.period_handlers.outlier_filtering import filter_price_outliers
from custom_components.tibber_prices.coordinator.period_handlers.relaxation import calculate_periods_with_relaxation
from custom_components.tibber_prices.coordinator.period_handlers.types import TibberPricesPeriodConfig
from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
from homeassistant.util import dt as dt_util

INDEX_2000 = 80


def _day(start: datetime, prices_ct: list[float]) -> list[dict]:
    return [
        {"startsAt": start + timedelta(minutes=15 * i), "total": price / 100, "level": "NORMAL"}
        for i, price in enumerate(prices_ct)
    ]


def _real_day() -> list[dict]:
    start = dt_util.parse_datetime("2026-12-06T00:00:00+01:00")
    assert start is not None
    return _day(start, load_json_array_fixture("prices_2026_12_06.json"))


@pytest.mark.unit
@pytest.mark.parametrize(
    ("reverse_sort", "smoothed"),
    [(None, True), (False, True), (True, False)],
)
def test_upward_spike_is_kept_for_peak_price(*, reverse_sort: bool | None, smoothed: bool) -> None:
    """The 20:00 spike is smoothed for best price and in both directions, never for peak price."""
    result = filter_price_outliers(_real_day(), reverse_sort=reverse_sort)

    assert result[INDEX_2000].get("_smoothed", False) is smoothed


@pytest.mark.unit
@pytest.mark.parametrize(("reverse_sort", "smoothed"), [(None, True), (True, True), (False, False)])
def test_downward_dip_is_kept_for_best_price(*, reverse_sort: bool | None, smoothed: bool) -> None:
    """A dip is smoothed for peak price and in both directions, never for best price."""
    prices = [20.0, *(30.0 + 0.1 * i for i in range(1, 11)), 40.0]
    prices[6] = 27.0
    start = dt_util.parse_datetime("2026-12-06T12:00:00+01:00")
    assert start is not None

    result = filter_price_outliers(_day(start, prices), reverse_sort=reverse_sort)

    assert result[6].get("_smoothed", False) is smoothed


@pytest.mark.unit
@pytest.mark.freeze_time("2026-12-06 16:15:00+01:00")
def test_evening_peak_keeps_its_spike_interval() -> None:
    """Regression for 2026-12-06: the peak period around 20:00 holds the 20:00 interval."""
    mock_coordinator = Mock()
    mock_coordinator.config_entry = Mock()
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

    spike = dt_util.parse_datetime("2026-12-06T20:00:00+01:00")
    periods = [(p["start"], p["end"]) for p in result["periods"]]
    assert any(start <= spike < end for start, end in periods), periods
