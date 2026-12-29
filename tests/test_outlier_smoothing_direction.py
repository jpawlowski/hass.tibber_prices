"""Outlier smoothing only works against the period's direction."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.logic.period_handlers.outlier_filtering import filter_price_outliers

INDEX_2000 = 80


@pytest.mark.unit
@pytest.mark.parametrize("reverse_sort", [None, False, True])
def test_crest_of_an_evening_peak_is_kept(prices_2026_12_06: list[dict], *, reverse_sort: bool | None) -> None:
    """20:00 at 57.79 ct between 57.17 and 57.27 ct is the top of the peak, not a spike."""
    result = filter_price_outliers(prices_2026_12_06, reverse_sort=reverse_sort)

    assert "_smoothed" not in result[INDEX_2000]


@pytest.mark.unit
@pytest.mark.parametrize(
    ("price", "reverse_sort", "smoothed"),
    [
        pytest.param(35.0, None, True, id="spike-both"),
        pytest.param(35.0, False, True, id="spike-best"),
        pytest.param(35.0, True, False, id="spike-peak"),
        pytest.param(27.0, None, True, id="dip-both"),
        pytest.param(27.0, True, True, id="dip-peak"),
        pytest.param(27.0, False, False, id="dip-best"),
    ],
)
def test_only_the_opposite_direction_is_smoothed(price: float, *, reverse_sort: bool | None, smoothed: bool) -> None:
    """A dip is kept for best price, a spike for peak price; without a direction both are smoothed."""
    prices = [20.0, 30.0, 30.3, 30.1, 30.2, 30.0, price, 30.2, 30.1, 30.3, 30.0, 40.0]
    start = datetime(2026, 12, 6, 12, tzinfo=ZoneInfo("Europe/Berlin"))
    intervals = [
        {"startsAt": start + timedelta(minutes=15 * i), "total": value / 100, "level": "NORMAL"}
        for i, value in enumerate(prices)
    ]

    result = filter_price_outliers(intervals, reverse_sort=reverse_sort)

    assert result[6].get("_smoothed", False) is smoothed
