"""Volatility of a price series: coefficient of variation, levels and the trend threshold factor."""

import statistics
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping


from custom_components.tibber_prices.logic.const import (
    CONF_VOLATILITY_THRESHOLD_HIGH,
    CONF_VOLATILITY_THRESHOLD_MODERATE,
    CONF_VOLATILITY_THRESHOLD_VERY_HIGH,
    DEFAULT_VOLATILITY_THRESHOLD_HIGH,
    DEFAULT_VOLATILITY_THRESHOLD_MODERATE,
    DEFAULT_VOLATILITY_THRESHOLD_VERY_HIGH,
    VOLATILITY_HIGH,
    VOLATILITY_LOW,
    VOLATILITY_MODERATE,
    VOLATILITY_VERY_HIGH,
)

MIN_PRICES_FOR_VOLATILITY = 2  # Minimum number of price values needed for volatility calculation


# Volatility factors for adaptive trend thresholds
# These multipliers adjust the base trend thresholds based on price volatility.
# The volatility *ranges* are user-configurable (threshold_moderate, threshold_high),
# but the *reaction strength* (factors) is fixed for predictable behavior.
# This separation allows users to adjust volatility classification without
# unexpectedly changing trend sensitivity.
#
# Factor selection based on lookahead volatility:
# - Below moderate threshold (e.g., <15%): Use 0.6 → 40% more sensitive
# - Moderate to high (e.g., 15-30%): Use 1.0 → as configured by user
# - High and above (e.g., ≥30%): Use 1.4 → 40% less sensitive (filters noise)
VOLATILITY_FACTOR_SENSITIVE = 0.6  # Low volatility → more responsive


VOLATILITY_FACTOR_NORMAL = 1.0  # Moderate volatility → baseline


VOLATILITY_FACTOR_INSENSITIVE = 1.4  # High volatility → noise filtering


def calculate_coefficient_of_variation(prices: list[float]) -> float | None:
    """
    Calculate coefficient of variation (CV) from price list.

    CV = (std_dev / mean) * 100, expressed as percentage.
    This is a standardized measure of volatility that works across different
    price levels and period lengths.

    Used by:
    - Volatility sensors (via calculate_volatility_with_cv)
    - Outlier filtering (adaptive confidence level)
    - Period statistics

    Args:
        prices: List of price values (in any unit)

    Returns:
        CV as percentage (e.g., 15.0 for 15%), or None if calculation not possible
        (fewer than 2 prices or mean is zero)

    Examples:
        - CV ~5-10%: Very stable prices
        - CV ~15-20%: Moderate variation
        - CV ~30-50%: High volatility
        - CV >50%: Extreme volatility

    """
    if len(prices) < MIN_PRICES_FOR_VOLATILITY:
        return None

    mean = statistics.mean(prices)
    if mean == 0:
        return None

    std_dev = statistics.stdev(prices)
    # Use abs(mean) for negative prices (Norway/Germany electricity markets)
    return (std_dev / abs(mean)) * 100


def get_volatility_thresholds(options: Mapping[str, Any]) -> dict[str, float]:
    """Return the configured volatility thresholds as keyword arguments for calculate_volatility_with_cv."""
    return {
        "threshold_moderate": options.get(CONF_VOLATILITY_THRESHOLD_MODERATE, DEFAULT_VOLATILITY_THRESHOLD_MODERATE),
        "threshold_high": options.get(CONF_VOLATILITY_THRESHOLD_HIGH, DEFAULT_VOLATILITY_THRESHOLD_HIGH),
        "threshold_very_high": options.get(CONF_VOLATILITY_THRESHOLD_VERY_HIGH, DEFAULT_VOLATILITY_THRESHOLD_VERY_HIGH),
    }


def calculate_volatility_with_cv(
    prices: list[float],
    threshold_moderate: float | None = None,
    threshold_high: float | None = None,
    threshold_very_high: float | None = None,
) -> tuple[str, float | None]:
    """
    Calculate volatility level AND coefficient of variation from price list.

    Returns both the level string (for sensor state) and the numeric CV value
    (for sensor attributes), allowing users to see the exact volatility percentage.

    Args:
        prices: List of price values (in any unit)
        threshold_moderate: Custom threshold for MODERATE level
        threshold_high: Custom threshold for HIGH level
        threshold_very_high: Custom threshold for VERY_HIGH level

    Returns:
        Tuple of (level, cv):
        - level: "LOW", "MODERATE", "HIGH", or "VERY_HIGH" (uppercase)
        - cv: Coefficient of variation as percentage (e.g., 15.0), or None if not calculable

    """
    cv = calculate_coefficient_of_variation(prices)
    if cv is None:
        return VOLATILITY_LOW, None

    # Use provided thresholds or fall back to constants
    t_moderate = threshold_moderate if threshold_moderate is not None else DEFAULT_VOLATILITY_THRESHOLD_MODERATE
    t_high = threshold_high if threshold_high is not None else DEFAULT_VOLATILITY_THRESHOLD_HIGH
    t_very_high = threshold_very_high if threshold_very_high is not None else DEFAULT_VOLATILITY_THRESHOLD_VERY_HIGH

    # Classify based on thresholds
    if cv < t_moderate:
        level = VOLATILITY_LOW
    elif cv < t_high:
        level = VOLATILITY_MODERATE
    elif cv < t_very_high:
        level = VOLATILITY_HIGH
    else:
        level = VOLATILITY_VERY_HIGH

    return level, cv


def calculate_volatility_level(
    prices: list[float],
    threshold_moderate: float | None = None,
    threshold_high: float | None = None,
    threshold_very_high: float | None = None,
) -> str:
    """
    Calculate volatility level from price list using coefficient of variation.

    Volatility indicates how much prices fluctuate during a period, which helps
    determine whether active load shifting is worthwhile. Uses the coefficient
    of variation (CV = std_dev / mean * 100%) for relative comparison that works
    across different price levels and period lengths.

    Args:
        prices: List of price values (in any unit, typically base currency units like EUR or NOK)
        threshold_moderate: Custom threshold for MODERATE level (default: use DEFAULT_VOLATILITY_THRESHOLD_MODERATE)
        threshold_high: Custom threshold for HIGH level (default: use DEFAULT_VOLATILITY_THRESHOLD_HIGH)
        threshold_very_high: Custom threshold for VERY_HIGH level (default: use DEFAULT_VOLATILITY_THRESHOLD_VERY_HIGH)

    Returns:
        Volatility level: "LOW", "MODERATE", "HIGH", or "VERY_HIGH" (uppercase)

    Examples:
        - CV < 15%: LOW → minimal optimization potential, prices relatively stable
        - 15% ≤ CV < 30%: MODERATE → some optimization worthwhile, noticeable variation
        - 30% ≤ CV < 50%: HIGH → strong optimization recommended, significant swings
        - CV ≥ 50%: VERY_HIGH → maximum optimization potential, extreme volatility

    Note:
        Requires at least 2 price values for calculation. Returns LOW if insufficient data.
        Works identically for short periods (2-3 intervals) and long periods (96 intervals/day).

    """
    level, _cv = calculate_volatility_with_cv(prices, threshold_moderate, threshold_high, threshold_very_high)
    return level


def _calculate_lookahead_volatility_factor(
    all_intervals: list[dict[str, Any]],
    lookahead_intervals: int,
    volatility_threshold_moderate: float,
    volatility_threshold_high: float,
) -> float:
    """
    Calculate volatility factor for adaptive thresholds based on lookahead period.

    Uses the same volatility calculation (coefficient of variation) as volatility sensors,
    ensuring consistent volatility interpretation across the integration.

    Args:
        all_intervals: List of price intervals (today + tomorrow)
        lookahead_intervals: Number of intervals to analyze for volatility
        volatility_threshold_moderate: Threshold for moderate volatility (%, e.g., 15)
        volatility_threshold_high: Threshold for high volatility (%, e.g., 30)

    Returns:
        Multiplier for base threshold:
        - 0.6 for low volatility (< moderate threshold)
        - 1.0 for moderate volatility (moderate to high threshold)
        - 1.4 for high volatility (>= high threshold)

    """
    if len(all_intervals) < lookahead_intervals:
        # Insufficient data - use default factor (no adjustment)
        return 1.0

    # Extract prices from next N intervals
    lookahead_prices = [
        float(interval["total"])
        for interval in all_intervals[:lookahead_intervals]
        if "total" in interval and interval["total"] is not None
    ]

    return calculate_volatility_factor(lookahead_prices, volatility_threshold_moderate, volatility_threshold_high)


def calculate_volatility_factor(
    prices: list[float],
    volatility_threshold_moderate: float,
    volatility_threshold_high: float,
) -> float:
    """
    Map the volatility of `prices` to the trend threshold multiplier (0.6 / 1.0 / 1.4).

    Uses the same coefficient of variation as the volatility sensors, so volatility is
    interpreted the same way across the integration. 1.0 for an empty list.
    """
    if not prices:
        return 1.0

    volatility_level = calculate_volatility_level(
        prices=prices,
        threshold_moderate=volatility_threshold_moderate,
        threshold_high=volatility_threshold_high,
        # Note: We don't use VERY_HIGH threshold here, only LOW/MODERATE/HIGH matter for factor
    )

    # Map volatility level to adjustment factor
    if volatility_level == VOLATILITY_LOW:
        factor = VOLATILITY_FACTOR_SENSITIVE  # 0.6 → More sensitive trend detection
    elif volatility_level in (VOLATILITY_MODERATE, VOLATILITY_HIGH):
        # Treat MODERATE and HIGH the same for trend detection
        # HIGH volatility means noisy data, so we need less sensitive thresholds
        factor = VOLATILITY_FACTOR_NORMAL if volatility_level == VOLATILITY_MODERATE else VOLATILITY_FACTOR_INSENSITIVE
    else:  # VOLATILITY_VERY_HIGH (should not occur with our thresholds, but handle it)
        factor = VOLATILITY_FACTOR_INSENSITIVE  # 1.4 → Less sensitive (filter noise)

    return factor
