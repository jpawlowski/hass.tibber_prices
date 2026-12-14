"""Price trend over the coming intervals."""

from typing import Any

from custom_components.tibber_prices.logic.const import (
    DEFAULT_VOLATILITY_THRESHOLD_HIGH,
    DEFAULT_VOLATILITY_THRESHOLD_MODERATE,
    PRICE_TREND_FALLING,
    PRICE_TREND_MAPPING,
    PRICE_TREND_RISING,
    PRICE_TREND_STABLE,
    PRICE_TREND_STRONGLY_FALLING,
    PRICE_TREND_STRONGLY_RISING,
)
from custom_components.tibber_prices.logic.price.volatility import _calculate_lookahead_volatility_factor


def calculate_price_trend(
    current_interval_price: float,
    future_average: float,
    threshold_rising: float = 3.0,
    threshold_falling: float = -3.0,
    *,
    threshold_strongly_rising: float = 9.0,
    threshold_strongly_falling: float = -9.0,
    min_abs_diff: float = 0.0,
    min_abs_diff_strongly: float = 0.0,
    volatility_adjustment: bool = True,
    lookahead_intervals: int | None = None,
    all_intervals: list[dict[str, Any]] | None = None,
    volatility_threshold_moderate: float = DEFAULT_VOLATILITY_THRESHOLD_MODERATE,
    volatility_threshold_high: float = DEFAULT_VOLATILITY_THRESHOLD_HIGH,
) -> tuple[str, float, int, float]:
    """
    Calculate price trend by comparing current price with future average.

    Uses a 5-level trend scale with integer values for automation comparisons:
    - strongly_falling (-2): difference <= strongly_falling_threshold
    - falling (-1): difference <= falling_threshold
    - stable (0): difference between thresholds
    - rising (+1): difference >= rising_threshold
    - strongly_rising (+2): difference >= strongly_rising_threshold

    The strong thresholds are independently configurable (not derived from base
    thresholds), allowing fine-grained control over trend sensitivity.

    Supports volatility-adaptive thresholds: when enabled, the effective threshold
    is adjusted based on price volatility in the lookahead period. This makes the
    trend detection more sensitive during stable periods and less noisy during
    volatile periods.

    Uses the same volatility thresholds as configured for volatility sensors,
    ensuring consistent volatility interpretation across the integration.

    Additionally supports minimum absolute price difference thresholds (noise floor)
    to prevent tiny absolute changes from triggering trends at low price levels.
    Both percentage AND absolute conditions must be met for a trend to be detected.

    Args:
        current_interval_price: Current interval price
        future_average: Average price of future intervals
        threshold_rising: Base threshold for rising trend (%, positive, default 3%)
        threshold_falling: Base threshold for falling trend (%, negative, default -3%)
        threshold_strongly_rising: Threshold for strongly rising (%, positive, default 6%)
        threshold_strongly_falling: Threshold for strongly falling (%, negative, default -6%)
        min_abs_diff: Minimum absolute price difference for rising/falling (base currency, 0=disabled)
        min_abs_diff_strongly: Minimum absolute price difference for strongly rising/falling (base currency, 0=disabled)
        volatility_adjustment: Enable volatility-adaptive thresholds (default True)
        lookahead_intervals: Number of intervals in trend period for volatility calc
        all_intervals: Price intervals (today + tomorrow) for volatility calculation
        volatility_threshold_moderate: User-configured moderate volatility threshold (%)
        volatility_threshold_high: User-configured high volatility threshold (%)

    Returns:
        Tuple of (trend_state, difference_percentage, trend_value, volatility_factor)
        trend_state: PRICE_TREND_* constant (e.g., "strongly_rising")
        difference_percentage: % change from current to future ((future - current) / current * 100)
        trend_value: Integer value from -2 to +2 for automation comparisons
        volatility_factor: Applied multiplier (0.6/1.0/1.4) for threshold transparency

    Note:
        Volatility adjustment factor:
        - Low volatility (<15%): factor 0.6 → more sensitive (e.g., 3% → 1.8%)
        - Moderate volatility (15-35%): factor 1.0 → as configured (3%)
        - High volatility (>35%): factor 1.4 → less sensitive (e.g., 3% → 4.2%)

    """
    if current_interval_price == 0:
        # Avoid division by zero - return stable trend
        return PRICE_TREND_STABLE, 0.0, PRICE_TREND_MAPPING[PRICE_TREND_STABLE], 1.0

    # Apply volatility adjustment if enabled and data available
    volatility_factor = 1.0
    if volatility_adjustment and lookahead_intervals and all_intervals:
        volatility_factor = _calculate_lookahead_volatility_factor(
            all_intervals, lookahead_intervals, volatility_threshold_moderate, volatility_threshold_high
        )

    # Calculate percentage difference from current to future
    # CRITICAL: Use abs() for negative prices to get correct percentage direction
    # Example: current=-10, future=-5 → diff=5, pct=5/abs(-10)*100=+50% (correctly shows rising)
    diff_pct = ((future_average - current_interval_price) / abs(current_interval_price)) * 100

    trend = classify_price_trend(
        diff_pct,
        abs(future_average - current_interval_price),
        volatility_factor=volatility_factor,
        threshold_rising=threshold_rising,
        threshold_falling=threshold_falling,
        threshold_strongly_rising=threshold_strongly_rising,
        threshold_strongly_falling=threshold_strongly_falling,
        min_abs_diff=min_abs_diff,
        min_abs_diff_strongly=min_abs_diff_strongly,
    )
    return trend, diff_pct, PRICE_TREND_MAPPING[trend], volatility_factor


def classify_price_trend(
    diff_pct: float,
    abs_diff: float,
    *,
    volatility_factor: float = 1.0,
    threshold_rising: float = 3.0,
    threshold_falling: float = -3.0,
    threshold_strongly_rising: float = 9.0,
    threshold_strongly_falling: float = -9.0,
    min_abs_diff: float = 0.0,
    min_abs_diff_strongly: float = 0.0,
) -> str:
    """
    Classify a price change into the 5-level trend scale.

    Shared by the price outlook (level comparison) and the price trend (trend line), so
    both use the same thresholds, volatility adjustment and noise floor.

    Args:
        diff_pct: Price change in percent
        abs_diff: Absolute price change (base currency), for the noise floor
        volatility_factor: Multiplier applied to all percentage thresholds
        threshold_rising: Base threshold for rising (%, positive)
        threshold_falling: Base threshold for falling (%, negative)
        threshold_strongly_rising: Threshold for strongly rising (%, positive)
        threshold_strongly_falling: Threshold for strongly falling (%, negative)
        min_abs_diff: Minimum absolute change for rising/falling (0 = disabled)
        min_abs_diff_strongly: Minimum absolute change for strongly rising/falling (0 = disabled)

    Returns:
        PRICE_TREND_* constant

    """
    # Both percentage AND absolute minimum conditions must be met.
    # This prevents tiny absolute changes (e.g., 0.15 ct at 5 ct/kWh) from triggering trends.
    if diff_pct >= threshold_strongly_rising * volatility_factor and abs_diff >= min_abs_diff_strongly:
        return PRICE_TREND_STRONGLY_RISING
    if diff_pct >= threshold_rising * volatility_factor and abs_diff >= min_abs_diff:
        return PRICE_TREND_RISING
    if diff_pct <= threshold_strongly_falling * volatility_factor and abs_diff >= min_abs_diff_strongly:
        return PRICE_TREND_STRONGLY_FALLING
    if diff_pct <= threshold_falling * volatility_factor and abs_diff >= min_abs_diff:
        return PRICE_TREND_FALLING
    return PRICE_TREND_STABLE
