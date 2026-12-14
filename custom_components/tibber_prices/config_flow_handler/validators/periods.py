"""Range checks for the best and peak price period options."""

from custom_components.tibber_prices.const import (
    MAX_DISTANCE_PERCENTAGE,
    MAX_FLEX_PERCENTAGE,
    MAX_GAP_COUNT,
    MAX_MIN_PERIODS,
    MAX_RELAXATION_ATTEMPTS,
    MIN_GAP_COUNT,
    MIN_PERIOD_LENGTH,
    MIN_RELAXATION_ATTEMPTS,
)


def validate_period_length(minutes: int) -> bool:
    """
    Validate period length is a positive multiple of 15 minutes.

    Args:
        minutes: Period length in minutes

    Returns:
        True if length is valid (multiple of 15, at least MIN_PERIOD_LENGTH)

    """
    return minutes % 15 == 0 and minutes >= MIN_PERIOD_LENGTH


def validate_flex_percentage(flex: float) -> bool:
    """
    Validate flexibility percentage is within bounds.

    Args:
        flex: Flexibility percentage (can be negative for peak price)

    Returns:
        True if percentage is valid (-MAX_FLEX to +MAX_FLEX)

    """
    return -MAX_FLEX_PERCENTAGE <= flex <= MAX_FLEX_PERCENTAGE


def validate_min_periods(count: int) -> bool:
    """
    Validate minimum periods count is reasonable.

    Args:
        count: Number of minimum periods per day

    Returns:
        True if count is valid (1 to MAX_MIN_PERIODS)

    """
    return 1 <= count <= MAX_MIN_PERIODS


def validate_distance_percentage(distance: float) -> bool:
    """
    Validate distance from average percentage (for Peak Price - positive values).

    Args:
        distance: Distance percentage (0-50% is typical range)

    Returns:
        True if distance is valid (0-MAX_DISTANCE_PERCENTAGE)

    """
    return 0.0 <= distance <= MAX_DISTANCE_PERCENTAGE


def validate_best_price_distance_percentage(distance: float) -> bool:
    """
    Validate distance from average percentage (for Best Price - negative values).

    Args:
        distance: Distance percentage (-50% to 0% range, negative = below average)

    Returns:
        True if distance is valid (-MAX_DISTANCE_PERCENTAGE to 0)

    """
    return -MAX_DISTANCE_PERCENTAGE <= distance <= 0.0


def validate_gap_count(count: int) -> bool:
    """
    Validate gap count is within bounds.

    Args:
        count: Gap count (0-8)

    Returns:
        True if count is valid (MIN_GAP_COUNT to MAX_GAP_COUNT)

    """
    return MIN_GAP_COUNT <= count <= MAX_GAP_COUNT


def validate_relaxation_attempts(attempts: int) -> bool:
    """
    Validate relaxation attempts count is within bounds.

    Args:
        attempts: Number of relaxation attempts (1-12)

    Returns:
        True if attempts is valid (MIN_RELAXATION_ATTEMPTS to MAX_RELAXATION_ATTEMPTS)

    """
    return MIN_RELAXATION_ATTEMPTS <= attempts <= MAX_RELAXATION_ATTEMPTS
