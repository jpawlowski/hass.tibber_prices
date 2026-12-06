"""
Sensor platform-specific helper functions.

This module contains helper functions specific to the sensor platform:
- aggregate_price_data: Calculate average price from window data

For shared helper functions (used by both sensor and binary_sensor platforms),
see entity_utils/helpers.py:
- get_price_value: Price unit conversion
- get_rolling_hour_window: Rolling hour window (5 intervals, centered)
"""

from typing import TYPE_CHECKING, Any

from custom_components.tibber_prices.const import get_display_precision, get_display_unit_factor
from custom_components.tibber_prices.utils.average import calculate_mean, calculate_median

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry


def normalize_enum_state(value: Any) -> Any:
    """Lowercase a string status with underscores, so "awaiting market" is a valid ENUM option key."""
    return value.lower().replace(" ", "_") if isinstance(value, str) else value


def aggregate_average_data(
    window_data: list[dict],
    config_entry: ConfigEntry,
) -> tuple[float | None, float | None]:
    """
    Calculate average and median price from window data.

    Args:
        window_data: List of price interval dictionaries with 'total' key.
        config_entry: Config entry to get display unit configuration.

    Returns:
        Tuple of (average price, median price) in display currency units,
        or (None, None) if no prices.

    """
    prices = [float(i["total"]) for i in window_data if "total" in i]
    if not prices:
        return None, None
    # Calculate both mean and median
    mean = calculate_mean(prices)
    median = calculate_median(prices)
    # Convert to display currency unit based on configuration
    factor = get_display_unit_factor(config_entry)
    precision = get_display_precision(config_entry)
    return round(mean * factor, precision), round(median * factor, precision) if median is not None else None
