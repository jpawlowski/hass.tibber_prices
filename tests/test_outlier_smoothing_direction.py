"""Outlier smoothing only works against the period's direction."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.coordinator.period_handlers.outlier_filtering import filter_price_outliers

INDEX_2000 = 80


@pytest.mark.unit
@pytest.mark.parametrize(
    ("reverse_sort", "smoothed"),
    [(None, True), (False, True), (True, False)],
)
def test_upward_spike_is_kept_for_peak_price(
    prices_2026_12_06: list[dict], *, reverse_sort: bool | None, smoothed: bool
) -> None:
    """The 20:00 spike is smoothed for best price and in both directions, never for peak price."""
    result = filter_price_outliers(prices_2026_12_06, reverse_sort=reverse_sort)

    assert result[INDEX_2000].get("_smoothed", False) is smoothed


@pytest.mark.unit
@pytest.mark.parametrize(("reverse_sort", "smoothed"), [(None, True), (True, True), (False, False)])
def test_downward_dip_is_kept_for_best_price(*, reverse_sort: bool | None, smoothed: bool) -> None:
    """A dip is smoothed for peak price and in both directions, never for best price."""
    prices = [20.0, *(30.0 + 0.1 * i for i in range(1, 11)), 40.0]
    prices[6] = 27.0
    start = datetime(2026, 12, 6, 12, tzinfo=ZoneInfo("Europe/Berlin"))
    intervals = [
        {"startsAt": start + timedelta(minutes=15 * i), "total": price / 100, "level": "NORMAL"}
        for i, price in enumerate(prices)
    ]

    result = filter_price_outliers(intervals, reverse_sort=reverse_sort)

    assert result[6].get("_smoothed", False) is smoothed
