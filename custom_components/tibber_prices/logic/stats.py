"""Mean, median and 24-hour window statistics over interval lists."""

from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from custom_components.tibber_prices.logic.time import shift_real_time

if TYPE_CHECKING:
    from custom_components.tibber_prices.logic.time import TimeSource


def calculate_median(prices: list[float]) -> float | None:
    """
    Calculate median from a list of prices.

    Args:
        prices: List of price values

    Returns:
        Median price, or None if list is empty

    """
    if not prices:
        return None

    sorted_prices = sorted(prices)
    n = len(sorted_prices)

    if n % 2 == 0:
        # Even number of elements: average of middle two
        return (sorted_prices[n // 2 - 1] + sorted_prices[n // 2]) / 2
    # Odd number of elements: middle element
    return sorted_prices[n // 2]


def calculate_mean(prices: list[float]) -> float:
    """
    Calculate arithmetic mean (average) from a list of prices.

    Args:
        prices: List of price values (must not be empty)

    Returns:
        Mean price

    Raises:
        ValueError: If prices list is empty

    """
    if not prices:
        msg = "Cannot calculate mean of empty list"
        raise ValueError(msg)

    return sum(prices) / len(prices)


def _prices_in_24h_window(
    all_prices: list[dict],
    interval_start: datetime,
    *,
    leading: bool,
    time: TimeSource,
) -> list[float]:
    """
    Return the totals of the intervals starting in the 24 real hours before or after `interval_start`.

    A wall-clock day is 23 or 25 hours long on a clock-change day, so the bounds step in real time.
    """
    window_start = interval_start if leading else shift_real_time(interval_start, timedelta(hours=-24))
    window_end = shift_real_time(window_start, timedelta(hours=24))
    return [
        float(price_data["total"])
        for price_data in all_prices
        if (starts_at := time.get_interval_time(price_data)) is not None
        and time.is_time_in_period(window_start, window_end, starts_at)
    ]


def calculate_trailing_24h_mean(
    all_prices: list[dict],
    interval_start: datetime,
    *,
    time: TimeSource,
) -> tuple[float | None, float | None]:
    """
    Calculate trailing 24-hour mean and median price for a given interval.

    Args:
        all_prices: List of all price data (yesterday, today, tomorrow combined)
        interval_start: Start time of the interval to calculate mean for
        time: TimeSource instance (required)

    Returns:
        Tuple of (mean price, median price) for the 24 hours preceding the interval,
        or (None, None) if no data in window

    """
    prices_in_window = _prices_in_24h_window(all_prices, interval_start, leading=False, time=time)

    # Calculate mean and median
    # CRITICAL: Return None instead of 0.0 when no data available
    # With negative prices, 0.0 could be misinterpreted as a real mean value
    if prices_in_window:
        mean = calculate_mean(prices_in_window)
        median = calculate_median(prices_in_window)
        return mean, median
    return None, None


def calculate_leading_24h_mean(
    all_prices: list[dict],
    interval_start: datetime,
    *,
    time: TimeSource,
) -> tuple[float | None, float | None]:
    """
    Calculate leading 24-hour mean and median price for a given interval.

    Args:
        all_prices: List of all price data (yesterday, today, tomorrow combined)
        interval_start: Start time of the interval to calculate mean for
        time: TimeSource instance (required)

    Returns:
        Tuple of (mean price, median price) for up to 24 hours following the interval,
        or (None, None) if no data in window

    """
    prices_in_window = _prices_in_24h_window(all_prices, interval_start, leading=True, time=time)

    # Calculate mean and median
    # CRITICAL: Return None instead of 0.0 when no data available
    # With negative prices, 0.0 could be misinterpreted as a real mean value
    if prices_in_window:
        mean = calculate_mean(prices_in_window)
        median = calculate_median(prices_in_window)
        return mean, median
    return None, None


def calculate_trailing_24h_min(
    all_prices: list[dict],
    interval_start: datetime,
    *,
    time: TimeSource,
) -> float | None:
    """
    Calculate trailing 24-hour minimum price for a given interval.

    Args:
        all_prices: List of all price data (yesterday, today, tomorrow combined)
        interval_start: Start time of the interval to calculate minimum for
        time: TimeSource instance (required)

    Returns:
        Minimum price for the 24 hours preceding the interval, or None if no data in window

    """
    prices_in_window = _prices_in_24h_window(all_prices, interval_start, leading=False, time=time)

    # Calculate minimum
    # CRITICAL: Return None instead of 0.0 when no data available
    # With negative prices, 0.0 could be misinterpreted as a maximum value
    if prices_in_window:
        return min(prices_in_window)
    return None


def calculate_trailing_24h_max(
    all_prices: list[dict],
    interval_start: datetime,
    *,
    time: TimeSource,
) -> float | None:
    """
    Calculate trailing 24-hour maximum price for a given interval.

    Args:
        all_prices: List of all price data (yesterday, today, tomorrow combined)
        interval_start: Start time of the interval to calculate maximum for
        time: TimeSource instance (required)

    Returns:
        Maximum price for the 24 hours preceding the interval, or None if no data in window

    """
    prices_in_window = _prices_in_24h_window(all_prices, interval_start, leading=False, time=time)

    # Calculate maximum
    # CRITICAL: Return None instead of 0.0 when no data available
    # With negative prices, 0.0 could be misinterpreted as a real price value
    if prices_in_window:
        return max(prices_in_window)
    return None


def calculate_leading_24h_min(
    all_prices: list[dict],
    interval_start: datetime,
    *,
    time: TimeSource,
) -> float | None:
    """
    Calculate leading 24-hour minimum price for a given interval.

    Args:
        all_prices: List of all price data (yesterday, today, tomorrow combined)
        interval_start: Start time of the interval to calculate minimum for
        time: TimeSource instance (required)

    Returns:
        Minimum price for up to 24 hours following the interval, or None if no data in window

    """
    prices_in_window = _prices_in_24h_window(all_prices, interval_start, leading=True, time=time)

    # Calculate minimum
    # CRITICAL: Return None instead of 0.0 when no data available
    # With negative prices, 0.0 could be misinterpreted as a maximum value
    if prices_in_window:
        return min(prices_in_window)
    return None


def calculate_leading_24h_max(
    all_prices: list[dict],
    interval_start: datetime,
    *,
    time: TimeSource,
) -> float | None:
    """
    Calculate leading 24-hour maximum price for a given interval.

    Args:
        all_prices: List of all price data (yesterday, today, tomorrow combined)
        interval_start: Start time of the interval to calculate maximum for
        time: TimeSource instance (required)

    Returns:
        Maximum price for up to 24 hours following the interval, or None if no data in window

    """
    prices_in_window = _prices_in_24h_window(all_prices, interval_start, leading=True, time=time)

    # Calculate maximum
    # CRITICAL: Return None instead of 0.0 when no data available
    # With negative prices, 0.0 could be misinterpreted as a real price value
    if prices_in_window:
        return max(prices_in_window)
    return None
