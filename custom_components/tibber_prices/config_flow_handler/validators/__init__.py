"""Input validation and API checks for the tibber_prices flows."""

from custom_components.tibber_prices.config_flow_handler.validators.credentials import (
    TibberPricesCannotConnectError,
    TibberPricesInvalidAuthError,
    TibberPricesRateLimitedError,
    TibberPricesServiceError,
    validate_api_token,
)
from custom_components.tibber_prices.config_flow_handler.validators.periods import (
    validate_best_price_distance_percentage,
    validate_distance_percentage,
    validate_flex_percentage,
    validate_gap_count,
    validate_min_periods,
    validate_period_length,
    validate_relaxation_attempts,
)
from custom_components.tibber_prices.config_flow_handler.validators.thresholds import (
    validate_price_rating_threshold_high,
    validate_price_rating_threshold_low,
    validate_price_rating_thresholds,
    validate_price_trend_falling,
    validate_price_trend_rising,
    validate_price_trend_strongly_falling,
    validate_price_trend_strongly_rising,
    validate_volatility_threshold_high,
    validate_volatility_threshold_moderate,
    validate_volatility_threshold_very_high,
    validate_volatility_thresholds,
)

__all__ = [
    "TibberPricesCannotConnectError",
    "TibberPricesInvalidAuthError",
    "TibberPricesRateLimitedError",
    "TibberPricesServiceError",
    "validate_api_token",
    "validate_best_price_distance_percentage",
    "validate_distance_percentage",
    "validate_flex_percentage",
    "validate_gap_count",
    "validate_min_periods",
    "validate_period_length",
    "validate_price_rating_threshold_high",
    "validate_price_rating_threshold_low",
    "validate_price_rating_thresholds",
    "validate_price_trend_falling",
    "validate_price_trend_rising",
    "validate_price_trend_strongly_falling",
    "validate_price_trend_strongly_rising",
    "validate_relaxation_attempts",
    "validate_volatility_threshold_high",
    "validate_volatility_threshold_moderate",
    "validate_volatility_threshold_very_high",
    "validate_volatility_thresholds",
]
