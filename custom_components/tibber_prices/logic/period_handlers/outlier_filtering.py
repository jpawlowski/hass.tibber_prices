"""
Price outlier filtering for period calculation.

This module handles the detection and smoothing of single-interval price spikes
that would otherwise break up continuous periods. Outliers are only smoothed for
period formation - original prices are preserved for all statistics.

Uses statistical methods:
- Mean of the neighbors as the expected price, which is what a linear regression predicts in their middle
- Standard deviation of the neighbors for confidence thresholds
- Symmetry checking to avoid smoothing legitimate price shifts
- Volatility of the neighbors, and neighbors as far out as the candidate, for zigzag and cluster rejection

Every check looks at the neighbors only. Measured with the candidate among them, a large spike
looks like a volatile neighborhood and rejects itself.
"""

from datetime import datetime

from custom_components.tibber_prices.logic.const import DEFAULT_PRICE_TREND_MIN_PRICE_CHANGE
from custom_components.tibber_prices.logic.price.volatility import calculate_coefficient_of_variation

from .loggers import get_logger

_LOGGER = get_logger(__name__)
_LOGGER_DETAILS = get_logger(__name__, details=True)

# Fields filter_price_outliers() adds to a smoothed interval; read them through these names only
SMOOTHED_FIELD = "_smoothed"
ORIGINAL_PRICE_FIELD = "_original_price"

# Outlier filtering constants
MIN_CONTEXT_SIZE = 3  # Intervals needed before/after for analysis
VOLATILITY_THRESHOLD = 0.05  # 5% max relative std dev of the neighbors (zigzag)
# Noise floor of the trend sensors, half a cent or øre: among equal prices the confidence band has no
# width. No larger value for NOK and SEK is needed, their prices vary by more øre and widen the band.
MIN_SPIKE_DEVIATION = DEFAULT_PRICE_TREND_MIN_PRICE_CHANGE
SYMMETRY_THRESHOLD = 1.5  # Max std dev difference for symmetric spike
EXTREMES_PROTECTION_TOLERANCE = 0.001  # Protect prices within 0.1% of daily min/max from smoothing
# Stable context: the averages before and after a spike may differ by at most this share
# of the price before. Fixed on purpose: flex is a share of the gap between the daily
# extreme and the mean (#259), not relative to the price, so it can't serve here.
CONTEXT_STABILITY_RATIO = 0.15

# Adaptive confidence level constants
# Uses coefficient of variation (CV) from logic/price/volatility.py for consistency with volatility sensors
# On flat days (low CV), we're more conservative (higher confidence = fewer smoothed)
# On volatile days (high CV), we're more aggressive (lower confidence = more smoothed)
CONFIDENCE_LEVEL_MIN = 1.5  # Minimum confidence (volatile days: smooth more aggressively)
CONFIDENCE_LEVEL_MAX = 2.5  # Maximum confidence (flat days: smooth more conservatively)
CONFIDENCE_LEVEL_DEFAULT = 2.0  # Default: 95% confidence interval (2 std devs)
# CV thresholds for adaptive confidence (align with volatility sensor defaults)
# These are in percentage points (e.g., 10.0 = 10% CV)
DAILY_CV_LOW = 10.0  # ≤10% CV = flat day (use max confidence)
DAILY_CV_HIGH = 30.0  # ≥30% CV = volatile day (use min confidence)

# Module-local log indentation (each module starts at level 0)
INDENT_L0 = ""  # All logs in this module (no indentation needed)


def _calculate_statistics(prices: list[float]) -> dict[str, float]:
    """
    Calculate statistical measures for price context.

    Args:
        prices: List of price values

    Returns:
        Dictionary with:
        - mean: Average price
        - std_dev: Standard deviation

    """
    n = len(prices)
    mean = sum(prices) / n

    variance = sum((p - mean) ** 2 for p in prices) / n
    std_dev = variance**0.5

    return {
        "mean": mean,
        "std_dev": std_dev,
    }


def _check_symmetry(avg_before: float, avg_after: float, std_dev: float) -> bool:
    """
    Check if spike is symmetric (returns to baseline).

    A symmetric spike has similar average prices before and after the spike.
    Asymmetric spikes might indicate legitimate price level changes and should
    not be smoothed.

    Args:
        avg_before: Average price before spike
        avg_after: Average price after spike
        std_dev: Standard deviation of context prices

    Returns:
        True if symmetric (should smooth), False if asymmetric (should keep)

    """
    difference = abs(avg_after - avg_before)
    threshold = SYMMETRY_THRESHOLD * std_dev

    return difference <= threshold


def _is_zigzag_or_cluster(price: float, context_prices: list[float], stats: dict[str, float]) -> bool:
    """
    Check the neighbors for a zigzag or for further spikes next to the candidate.

    Args:
        price: Price of the candidate
        context_prices: Prices of the neighbors, without the candidate
        stats: Statistics of the neighbors

    Returns:
        True if the neighbors vary too much, or if one of them is closer to the candidate than to
        the expected price, so that the candidate is not alone (reject smoothing)

    """
    if stats["std_dev"] > VOLATILITY_THRESHOLD * abs(stats["mean"]):
        return True
    return any(abs(neighbor - price) < abs(neighbor - stats["mean"]) for neighbor in context_prices)


def _validate_spike_candidate(
    current: dict, context_before: list[dict], context_after: list[dict], stats: dict[str, float]
) -> bool:
    """Run stability, symmetry, and volatility checks on the neighbors before smoothing."""
    starts_at = current.get("startsAt", "unknown interval")
    avg_before = sum(x["total"] for x in context_before) / len(context_before)
    avg_after = sum(x["total"] for x in context_after) / len(context_after)

    context_diff_pct = abs(avg_after - avg_before) / avg_before if avg_before > 0 else 0
    if context_diff_pct > CONTEXT_STABILITY_RATIO:
        _LOGGER_DETAILS.debug(
            "%sInterval %s: Context unstable (%.1f%% change) - not a spike",
            INDENT_L0,
            starts_at,
            context_diff_pct * 100,
        )
        return False

    if not _check_symmetry(avg_before, avg_after, stats["std_dev"]):
        _LOGGER_DETAILS.debug(
            "%sSpike at %s rejected: Asymmetric (before=%.2f, after=%.2f ct/kWh)",
            INDENT_L0,
            starts_at,
            avg_before * 100,
            avg_after * 100,
        )
        return False

    context_prices = [x["total"] for x in context_before + context_after]
    if _is_zigzag_or_cluster(current["total"], context_prices, stats):
        _LOGGER_DETAILS.debug("%sSpike at %s rejected: Zigzag/cluster pattern detected", INDENT_L0, starts_at)
        return False

    return True


def _calculate_daily_extremes(intervals: list[dict]) -> dict[str, tuple[float, float]]:
    """
    Calculate daily min/max prices for each day in the interval list.

    These extremes are used to protect reference prices from being smoothed.
    The daily minimum is the reference for best_price periods, and the daily
    maximum is the reference for peak_price periods - smoothing these would
    break period detection.

    Args:
        intervals: List of price intervals with 'startsAt' and 'total' keys

    Returns:
        Dict mapping date strings to (min_price, max_price) tuples

    """
    daily_prices: dict[str, list[float]] = {}

    for interval in intervals:
        starts_at = interval.get("startsAt")
        if starts_at is None:
            continue

        # Handle both datetime objects and ISO strings
        dt = datetime.fromisoformat(starts_at) if isinstance(starts_at, str) else starts_at

        date_key = dt.strftime("%Y-%m-%d")
        price = float(interval["total"])
        daily_prices.setdefault(date_key, []).append(price)

    # Calculate min/max for each day
    return {date_key: (min(prices), max(prices)) for date_key, prices in daily_prices.items()}


def _calculate_daily_cv(intervals: list[dict]) -> dict[str, float]:
    """
    Calculate daily coefficient of variation (CV) for each day.

    Uses the same CV calculation as volatility sensors for consistency.
    CV = (std_dev / mean) * 100, expressed as percentage.

    Used to adapt the confidence level for outlier detection:
    - Flat days (low CV): Higher confidence → fewer false positives
    - Volatile days (high CV): Lower confidence → catch more real outliers

    Args:
        intervals: List of price intervals with 'startsAt' and 'total' keys

    Returns:
        Dict mapping date strings to CV percentage (e.g., 15.0 for 15% CV)

    """
    daily_prices: dict[str, list[float]] = {}

    for interval in intervals:
        starts_at = interval.get("startsAt")
        if starts_at is None:
            continue

        dt = datetime.fromisoformat(starts_at) if isinstance(starts_at, str) else starts_at
        date_key = dt.strftime("%Y-%m-%d")
        price = float(interval["total"])
        daily_prices.setdefault(date_key, []).append(price)

    # Calculate CV using the shared function from logic/price/volatility.py
    result = {}
    for date_key, prices in daily_prices.items():
        cv = calculate_coefficient_of_variation(prices)
        result[date_key] = cv if cv is not None else 0.0
    return result


def _get_adaptive_confidence_level(
    interval: dict,
    daily_cv: dict[str, float],
) -> float:
    """
    Get adaptive confidence level based on daily coefficient of variation (CV).

    Maps daily CV to confidence level:
    - Low CV (≤10%): High confidence (2.5) → conservative, fewer smoothed
    - High CV (≥30%): Low confidence (1.5) → aggressive, more smoothed
    - Between: Linear interpolation

    Uses the same CV calculation as volatility sensors for consistency.

    Args:
        interval: Price interval dict with 'startsAt' key
        daily_cv: Dict from _calculate_daily_cv()

    Returns:
        Confidence level multiplier for std_dev threshold

    """
    starts_at = interval.get("startsAt")
    if starts_at is None:
        return CONFIDENCE_LEVEL_DEFAULT

    dt = datetime.fromisoformat(starts_at) if isinstance(starts_at, str) else starts_at
    date_key = dt.strftime("%Y-%m-%d")

    cv = daily_cv.get(date_key, 0.0)

    # Linear interpolation between LOW and HIGH CV
    # Low CV → high confidence (conservative)
    # High CV → low confidence (aggressive)
    if cv <= DAILY_CV_LOW:
        return CONFIDENCE_LEVEL_MAX
    if cv >= DAILY_CV_HIGH:
        return CONFIDENCE_LEVEL_MIN

    # Linear interpolation: as CV increases, confidence decreases
    ratio = (cv - DAILY_CV_LOW) / (DAILY_CV_HIGH - DAILY_CV_LOW)
    return CONFIDENCE_LEVEL_MAX - (ratio * (CONFIDENCE_LEVEL_MAX - CONFIDENCE_LEVEL_MIN))


def _is_daily_extreme(
    interval: dict,
    daily_extremes: dict[str, tuple[float, float]],
    tolerance: float = EXTREMES_PROTECTION_TOLERANCE,
) -> bool:
    """
    Check if an interval's price is at or very near a daily extreme.

    Prices at daily extremes should never be smoothed because:
    - Daily minimum is the reference for best_price period detection
    - Daily maximum is the reference for peak_price period detection
    - Smoothing these would cause periods to miss their most important intervals

    Args:
        interval: Price interval dict with 'startsAt' and 'total' keys
        daily_extremes: Dict from _calculate_daily_extremes()
        tolerance: Relative tolerance for matching (default 0.1%)

    Returns:
        True if the price is at or very near a daily min or max

    """
    starts_at = interval.get("startsAt")
    if starts_at is None:
        return False

    # Handle both datetime objects and ISO strings
    dt = datetime.fromisoformat(starts_at) if isinstance(starts_at, str) else starts_at

    date_key = dt.strftime("%Y-%m-%d")
    if date_key not in daily_extremes:
        return False

    price = float(interval["total"])
    daily_min, daily_max = daily_extremes[date_key]

    # Check if price is within tolerance of daily min or max
    # Using relative tolerance: |price - extreme| <= |extreme| * tolerance
    min_threshold = daily_min + abs(daily_min) * tolerance
    max_threshold = daily_max - abs(daily_max) * tolerance

    return price <= min_threshold or price >= max_threshold


def filter_price_outliers(intervals: list[dict], *, reverse_sort: bool | None = None) -> list[dict]:
    """
    Filter single-interval price spikes within stable sequences.

    Uses statistical methods to detect and smooth isolated spikes:
    - Mean of three neighbors on each side as the expected price (on a trend, the price in their middle)
    - Standard deviation for confidence intervals (adapts to volatility)
    - Symmetry checking (avoids smoothing legitimate price shifts)
    - Volatility and distance of the neighbors (rejects zigzag and spike clusters)

    This runs BEFORE period formation to smooth out brief anomalies that would
    otherwise break continuous periods. Original prices are preserved for all
    statistics.

    With ``reverse_sort`` set, only spikes against the period's direction are smoothed:
    dips for peak price (True), spikes for best price (False). A spike in the period's own
    direction already passes the criteria; smoothing it could only cut a period in two.

    Args:
        intervals: Price intervals to filter (typically 96 for yesterday/today/tomorrow)
        reverse_sort: True for peak price, False for best price, None to smooth both directions

    Returns:
        Intervals with smoothed prices (marked with _smoothed flag)

    """
    # Calculate daily extremes to protect reference prices from smoothing
    # Daily min is the reference for best_price, daily max for peak_price
    daily_extremes = _calculate_daily_extremes(intervals)

    # Calculate daily coefficient of variation (CV) for adaptive confidence levels
    # Uses same CV calculation as volatility sensors for consistency
    # Flat days → conservative smoothing, volatile days → aggressive smoothing
    daily_cv = _calculate_daily_cv(intervals)

    # Log CV info for debugging (CV is in percentage points, e.g., 15.0 = 15%)
    cv_info = ", ".join(f"{date}: {cv:.1f}%" for date, cv in sorted(daily_cv.items()))
    _LOGGER.info(
        "%sSmoothing price outliers: %d intervals, stable context ≤%.0f%%, daily CV: %s",
        INDENT_L0,
        len(intervals),
        CONTEXT_STABILITY_RATIO * 100,
        cv_info,
    )

    protected_count = 0

    result = []
    smoothed_count = 0

    for i, current in enumerate(intervals):
        current_price = current["total"]

        # CRITICAL: Never smooth daily extremes - they are the reference prices!
        # Smoothing the daily min would break best_price period detection,
        # smoothing the daily max would break peak_price period detection.
        if _is_daily_extreme(current, daily_extremes):
            result.append(current)
            protected_count += 1
            _LOGGER_DETAILS.debug(
                "%sProtected daily extreme at %s: %.2f ct/kWh (not smoothed)",
                INDENT_L0,
                current.get("startsAt", f"index {i}"),
                current_price * 100,
            )
            continue

        # Get context windows (3 intervals before and after)
        context_before = intervals[max(0, i - MIN_CONTEXT_SIZE) : i]
        context_after = intervals[i + 1 : min(len(intervals), i + 1 + MIN_CONTEXT_SIZE)]

        # Need sufficient context on both sides
        if len(context_before) < MIN_CONTEXT_SIZE or len(context_after) < MIN_CONTEXT_SIZE:
            result.append(current)
            continue

        # Calculate statistics for combined context (excluding current interval)
        context_prices = [x["total"] for x in context_before + context_after]
        stats = _calculate_statistics(context_prices)

        # The candidate sits in the middle of its neighbors, where a linear regression over
        # them predicts exactly their mean, whatever the slope
        expected_price = stats["mean"]

        # Calculate how far current price deviates from expected
        residual = abs(current_price - expected_price)

        # Adaptive confidence level based on daily CV:
        # - Flat days (low CV): higher confidence (2.5) → fewer false positives
        # - Volatile days (high CV): lower confidence (1.5) → catch more real spikes
        confidence_level = _get_adaptive_confidence_level(current, daily_cv)
        tolerance = stats["std_dev"] * confidence_level

        # Not a spike if within tolerance, or too small to matter
        if residual <= tolerance or residual < MIN_SPIKE_DEVIATION:
            result.append(current)
            continue

        if reverse_sort is not None and (current_price > expected_price) == reverse_sort:
            result.append(current)
            _LOGGER_DETAILS.debug(
                "%sSpike at %s kept: %.2f ct/kWh lies in the %s direction",
                INDENT_L0,
                current.get("startsAt", f"index {i}"),
                current_price * 100,
                "peak price" if reverse_sort else "best price",
            )
            continue

        # SPIKE CANDIDATE DETECTED - Now validate
        if not _validate_spike_candidate(current, context_before, context_after, stats):
            result.append(current)
            continue

        # ALL CHECKS PASSED - Smooth the spike
        smoothed = current.copy()
        smoothed["total"] = expected_price
        smoothed[SMOOTHED_FIELD] = True
        smoothed[ORIGINAL_PRICE_FIELD] = current_price

        result.append(smoothed)
        smoothed_count += 1

        _LOGGER_DETAILS.debug(
            "%sSmoothed spike at %s: %.2f → %.2f ct/kWh (residual: %.2f, tolerance: %.2f, confidence: %.2f)",
            INDENT_L0,
            current.get("startsAt", f"index {i}"),
            current_price * 100,
            expected_price * 100,
            residual * 100,
            tolerance * 100,
            confidence_level,
        )

    if smoothed_count > 0 or protected_count > 0:
        _LOGGER.info(
            "%sPrice outlier smoothing complete: %d smoothed, %d protected (daily extremes)",
            INDENT_L0,
            smoothed_count,
            protected_count,
        )

    return result


def restore_original_prices(intervals: list[dict]) -> list[dict]:
    """Return the intervals with the prices they had before filter_price_outliers(), without its fields."""
    return [
        {key: value for key, value in interval.items() if key not in (SMOOTHED_FIELD, ORIGINAL_PRICE_FIELD)}
        | {"total": interval[ORIGINAL_PRICE_FIELD]}
        if ORIGINAL_PRICE_FIELD in interval
        else interval
        for interval in intervals
    ]
