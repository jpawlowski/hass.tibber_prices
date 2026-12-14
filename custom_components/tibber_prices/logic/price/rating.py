"""Price differences and rating levels, and enriching intervals with them."""

from datetime import UTC, datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from custom_components.tibber_prices.logic.time import TimeSource

from custom_components.tibber_prices.logic.const import (
    DEFAULT_PRICE_LEVEL_GAP_TOLERANCE,
    DEFAULT_PRICE_RATING_GAP_TOLERANCE,
    DEFAULT_PRICE_RATING_HYSTERESIS,
    PRICE_RATING_NORMAL,
)
from custom_components.tibber_prices.logic.price.distribution import calculate_trailing_average_for_interval
from custom_components.tibber_prices.logic.price.gaps import _apply_level_gap_tolerance, _apply_rating_gap_tolerance

_LOGGER = logging.getLogger(__name__)


def calculate_difference_percentage(
    current_interval_price: float,
    trailing_average: float | None,
) -> float | None:
    """
    Calculate the difference percentage between current price and trailing average.

    This mimics the API's "difference" field from priceRating endpoint.

    CRITICAL: For negative averages, use absolute value to get meaningful percentage.
    Example: current=10 ct, average=-10 ct
    - Wrong: (10-(-10))/-10 = -200% (would rate as "cheap" despite being expensive)
    - Right: (10-(-10))/abs(-10) = +200% (correctly rates as "expensive")

    Args:
        current_interval_price: The current interval's price
        trailing_average: The 24-hour trailing average price

    Returns:
        The percentage difference: ((current - average) / abs(average)) * 100
        or None if trailing_average is None or zero.

    """
    if trailing_average is None or trailing_average == 0:
        return None

    # Use absolute value of average to handle negative prices correctly
    return ((current_interval_price - trailing_average) / abs(trailing_average)) * 100


def calculate_rating_level(
    difference: float | None,
    threshold_low: float,
    threshold_high: float,
    *,
    previous_rating: str | None = None,
    hysteresis: float = 0.0,
) -> str | None:
    """
    Calculate the rating level based on difference percentage and thresholds.

    This mimics the API's "level" field from priceRating endpoint.

    Supports hysteresis to prevent flickering at threshold boundaries. When a previous
    rating is provided, the threshold for leaving that state is adjusted by the
    hysteresis value, requiring a more significant change to switch states.

    Args:
        difference: The difference percentage (from calculate_difference_percentage)
        threshold_low: The low threshold percentage (typically -100 to 0)
        threshold_high: The high threshold percentage (typically 0 to 100)
        previous_rating: The rating level of the previous interval (for hysteresis)
        hysteresis: The hysteresis percentage (default 0.0 = no hysteresis)

    Returns:
        "LOW" if difference <= threshold_low (adjusted by hysteresis)
        "HIGH" if difference >= threshold_high (adjusted by hysteresis)
        "NORMAL" otherwise
        None if difference is None

    Example with hysteresis=2.0 and threshold_low=-10:
        - To enter LOW from NORMAL: difference must be <= -10% (threshold_low)
        - To leave LOW back to NORMAL: difference must be > -8% (threshold_low + hysteresis)
        This creates a "dead zone" that prevents rapid switching at boundaries.

    """
    if difference is None:
        return None

    # CRITICAL: Validate threshold configuration
    # threshold_low must be less than threshold_high for meaningful classification
    if threshold_low >= threshold_high:
        _LOGGER.warning(
            "Invalid rating thresholds: threshold_low (%.2f) >= threshold_high (%.2f). "
            "Using NORMAL as fallback. Please check configuration.",
            threshold_low,
            threshold_high,
        )
        return PRICE_RATING_NORMAL

    # Apply hysteresis based on previous state
    # The idea: make it "harder" to leave the current state than to enter it
    if previous_rating == "LOW":
        # Currently LOW: need to exceed threshold_low + hysteresis to leave
        exit_threshold_low = threshold_low + hysteresis
        if difference <= exit_threshold_low:
            return "LOW"
        # Check if we should go to HIGH (rare, but possible with large price swings)
        if difference >= threshold_high:
            return "HIGH"
        return PRICE_RATING_NORMAL

    if previous_rating == "HIGH":
        # Currently HIGH: need to drop below threshold_high - hysteresis to leave
        exit_threshold_high = threshold_high - hysteresis
        if difference >= exit_threshold_high:
            return "HIGH"
        # Check if we should go to LOW (rare, but possible with large price swings)
        if difference <= threshold_low:
            return "LOW"
        return PRICE_RATING_NORMAL

    # No previous state or previous was NORMAL: use standard thresholds
    if difference <= threshold_low:
        return "LOW"

    if difference >= threshold_high:
        return "HIGH"

    return PRICE_RATING_NORMAL


def _process_price_interval(
    price_interval: dict[str, Any],
    all_prices: list[dict[str, Any]],
    threshold_low: float,
    threshold_high: float,
    *,
    previous_rating: str | None = None,
    hysteresis: float = 0.0,
) -> str | None:
    """
    Process a single price interval and add difference and rating_level.

    Args:
        price_interval: The price interval to process (modified in place)
        all_prices: All available price intervals for lookback calculation
        threshold_low: Low threshold percentage
        threshold_high: High threshold percentage
        previous_rating: The rating level of the previous interval (for hysteresis)
        hysteresis: The hysteresis percentage to prevent flickering

    Returns:
        The calculated rating_level (for use as previous_rating in next call)

    """
    starts_at = price_interval.get("startsAt")  # Already datetime object in local timezone
    if not starts_at:
        return previous_rating
    current_interval_price = price_interval.get("total")

    if current_interval_price is None:
        return previous_rating

    # Calculate trailing average
    trailing_avg = calculate_trailing_average_for_interval(starts_at, all_prices)

    # Calculate and set the difference and rating_level
    if trailing_avg is not None:
        difference = calculate_difference_percentage(float(current_interval_price), trailing_avg)
        price_interval["difference"] = difference

        # Calculate rating_level based on difference with hysteresis
        rating_level = calculate_rating_level(
            difference,
            threshold_low,
            threshold_high,
            previous_rating=previous_rating,
            hysteresis=hysteresis,
        )
        price_interval["rating_level"] = rating_level
        return rating_level

    # Set to None if we couldn't calculate (expected for intervals in first 24h)
    price_interval["difference"] = None
    price_interval["rating_level"] = None
    return None


def enrich_price_info_with_differences(
    all_intervals: list[dict[str, Any]],
    *,
    threshold_low: float | None = None,
    threshold_high: float | None = None,
    hysteresis: float | None = None,
    gap_tolerance: int | None = None,
    level_gap_tolerance: int | None = None,
    time: TimeSource | None = None,  # Used in production (via coordinator), kept for compatibility
) -> list[dict[str, Any]]:
    """
    Enrich price intervals with calculated 'difference' and 'rating_level' values.

    Computes the trailing 24-hour average, difference percentage, and rating level
    for intervals that have sufficient lookback data (in-place modification).

    Uses hysteresis to prevent flickering at threshold boundaries. When an interval's
    difference is near a threshold, hysteresis ensures that the rating only changes
    when there's a significant movement, not just minor fluctuations.

    After hysteresis, applies gap tolerance as post-processing to smooth out any
    remaining isolated rating changes (e.g., a single NORMAL interval surrounded
    by LOW intervals gets corrected to LOW).

    Similarly, applies level gap tolerance to smooth out isolated price level changes
    from Tibber's API (e.g., a single NORMAL interval surrounded by CHEAP intervals
    gets corrected to CHEAP).

    CRITICAL: Only enriches intervals that have at least 24 hours of prior data
    available. This is determined by checking if (interval_start - earliest_interval_start) >= 24h.
    Works independently of interval density (24 vs 96 intervals/day) and handles
    transition periods (e.g., Oct 1, 2025) correctly.

    CRITICAL: Intervals are processed in chronological order to properly apply
    hysteresis. The rating_level of each interval depends on the previous interval's
    rating to prevent rapid switching at threshold boundaries.

    Args:
        all_intervals: Flat list of all price intervals (day_before_yesterday + yesterday + today + tomorrow).
        threshold_low: Low threshold percentage for rating_level (defaults to -10)
        threshold_high: High threshold percentage for rating_level (defaults to 10)
        hysteresis: Hysteresis percentage to prevent flickering (defaults to 2.0)
        gap_tolerance: Max consecutive intervals to smooth out for rating_level (defaults to 1, 0 = disabled)
        level_gap_tolerance: Max consecutive intervals to smooth out for price level (defaults to 1, 0 = disabled)
        time: TimeSource instance (kept for API compatibility, not used)

    Returns:
        Same list (modified in-place) with 'difference' and 'rating_level' added
        to intervals that have full 24h lookback data. Intervals within the first
        24 hours remain unenriched.

    Note:
        Interval density changed on Oct 1, 2025 from 24 to 96 intervals/day.
        This function works correctly across this transition by using time-based
        rather than count-based logic.

    """
    threshold_low = threshold_low if threshold_low is not None else -10
    threshold_high = threshold_high if threshold_high is not None else 10
    hysteresis = hysteresis if hysteresis is not None else DEFAULT_PRICE_RATING_HYSTERESIS
    gap_tolerance = gap_tolerance if gap_tolerance is not None else DEFAULT_PRICE_RATING_GAP_TOLERANCE
    level_gap_tolerance = level_gap_tolerance if level_gap_tolerance is not None else DEFAULT_PRICE_LEVEL_GAP_TOLERANCE

    if not all_intervals:
        return all_intervals

    # Chronological order for the hysteresis, each interval after the previous one's rating_level.
    # In UTC, so the repeated hour when clocks go back sorts after the first one.
    intervals_with_time: list[tuple[dict[str, Any], datetime]] = sorted(
        (
            (interval, starts_at.astimezone(UTC))
            for interval in all_intervals
            if (starts_at := interval.get("startsAt")) is not None
        ),
        key=lambda x: x[1],
    )
    if not intervals_with_time:
        return all_intervals

    # Only intervals starting 24 real hours after the earliest one have a full lookback
    enrichment_boundary = intervals_with_time[0][1] + timedelta(hours=24)

    # Process intervals in chronological order (modifies in-place)
    # CRITICAL: Only enrich intervals that start >= 24h after earliest data
    enriched_count = 0
    skipped_count = 0
    previous_rating: str | None = None

    for price_interval, starts_at in intervals_with_time:
        # Skip if interval doesn't have full 24h lookback
        if starts_at < enrichment_boundary:
            skipped_count += 1
            continue

        # Process interval and get its rating for use as previous_rating in next iteration
        previous_rating = _process_price_interval(
            price_interval,
            all_intervals,
            threshold_low,
            threshold_high,
            previous_rating=previous_rating,
            hysteresis=hysteresis,
        )
        enriched_count += 1

    # Apply gap tolerance as post-processing step
    # This smooths out isolated rating changes that slip through hysteresis
    if gap_tolerance > 0:
        _apply_rating_gap_tolerance(all_intervals, gap_tolerance)

    # Apply level gap tolerance as post-processing step
    # This smooths out isolated price level changes from Tibber's API
    if level_gap_tolerance > 0:
        for interval in all_intervals:
            level = interval.get("level")
            if level is not None:
                interval.setdefault("_original_level", level)
        _apply_level_gap_tolerance(all_intervals, level_gap_tolerance)

    return all_intervals
