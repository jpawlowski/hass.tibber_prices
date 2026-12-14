"""Schemas for the price rating, price level and volatility option steps."""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

import probatio

from custom_components.tibber_prices.config_flow_handler.schemas.selectors import slider
from custom_components.tibber_prices.const import (
    CONF_PRICE_LEVEL_GAP_TOLERANCE,
    CONF_PRICE_RATING_GAP_TOLERANCE,
    CONF_PRICE_RATING_HYSTERESIS,
    CONF_PRICE_RATING_THRESHOLD_HIGH,
    CONF_PRICE_RATING_THRESHOLD_LOW,
    CONF_VOLATILITY_THRESHOLD_HIGH,
    CONF_VOLATILITY_THRESHOLD_MODERATE,
    CONF_VOLATILITY_THRESHOLD_VERY_HIGH,
    DEFAULT_PRICE_LEVEL_GAP_TOLERANCE,
    DEFAULT_PRICE_RATING_GAP_TOLERANCE,
    DEFAULT_PRICE_RATING_HYSTERESIS,
    DEFAULT_PRICE_RATING_THRESHOLD_HIGH,
    DEFAULT_PRICE_RATING_THRESHOLD_LOW,
    DEFAULT_VOLATILITY_THRESHOLD_HIGH,
    DEFAULT_VOLATILITY_THRESHOLD_MODERATE,
    DEFAULT_VOLATILITY_THRESHOLD_VERY_HIGH,
    MAX_PRICE_LEVEL_GAP_TOLERANCE,
    MAX_PRICE_RATING_GAP_TOLERANCE,
    MAX_PRICE_RATING_HYSTERESIS,
    MAX_PRICE_RATING_THRESHOLD_HIGH,
    MAX_PRICE_RATING_THRESHOLD_LOW,
    MAX_VOLATILITY_THRESHOLD_HIGH,
    MAX_VOLATILITY_THRESHOLD_MODERATE,
    MAX_VOLATILITY_THRESHOLD_VERY_HIGH,
    MIN_PRICE_LEVEL_GAP_TOLERANCE,
    MIN_PRICE_RATING_GAP_TOLERANCE,
    MIN_PRICE_RATING_HYSTERESIS,
    MIN_PRICE_RATING_THRESHOLD_HIGH,
    MIN_PRICE_RATING_THRESHOLD_LOW,
    MIN_VOLATILITY_THRESHOLD_HIGH,
    MIN_VOLATILITY_THRESHOLD_MODERATE,
    MIN_VOLATILITY_THRESHOLD_VERY_HIGH,
)


def get_price_rating_schema(options: Mapping[str, Any]) -> probatio.Schema:
    """Return schema for price rating configuration (thresholds and stabilization)."""
    return probatio.Schema(
        {
            probatio.Optional(
                CONF_PRICE_RATING_THRESHOLD_LOW,
                default=int(
                    options.get(
                        CONF_PRICE_RATING_THRESHOLD_LOW,
                        DEFAULT_PRICE_RATING_THRESHOLD_LOW,
                    )
                ),
            ): slider(MIN_PRICE_RATING_THRESHOLD_LOW, MAX_PRICE_RATING_THRESHOLD_LOW, unit="%"),
            probatio.Optional(
                CONF_PRICE_RATING_THRESHOLD_HIGH,
                default=int(
                    options.get(
                        CONF_PRICE_RATING_THRESHOLD_HIGH,
                        DEFAULT_PRICE_RATING_THRESHOLD_HIGH,
                    )
                ),
            ): slider(MIN_PRICE_RATING_THRESHOLD_HIGH, MAX_PRICE_RATING_THRESHOLD_HIGH, unit="%"),
            probatio.Optional(
                CONF_PRICE_RATING_HYSTERESIS,
                default=float(
                    options.get(
                        CONF_PRICE_RATING_HYSTERESIS,
                        DEFAULT_PRICE_RATING_HYSTERESIS,
                    )
                ),
            ): slider(MIN_PRICE_RATING_HYSTERESIS, MAX_PRICE_RATING_HYSTERESIS, step=0.5, unit="%"),
            probatio.Optional(
                CONF_PRICE_RATING_GAP_TOLERANCE,
                default=int(
                    options.get(
                        CONF_PRICE_RATING_GAP_TOLERANCE,
                        DEFAULT_PRICE_RATING_GAP_TOLERANCE,
                    )
                ),
            ): slider(MIN_PRICE_RATING_GAP_TOLERANCE, MAX_PRICE_RATING_GAP_TOLERANCE),
        }
    )


def get_price_level_schema(options: Mapping[str, Any]) -> probatio.Schema:
    """Return schema for Tibber price level stabilization (gap tolerance for API level field)."""
    return probatio.Schema(
        {
            probatio.Optional(
                CONF_PRICE_LEVEL_GAP_TOLERANCE,
                default=int(
                    options.get(
                        CONF_PRICE_LEVEL_GAP_TOLERANCE,
                        DEFAULT_PRICE_LEVEL_GAP_TOLERANCE,
                    )
                ),
            ): slider(MIN_PRICE_LEVEL_GAP_TOLERANCE, MAX_PRICE_LEVEL_GAP_TOLERANCE),
        }
    )


def get_volatility_schema(options: Mapping[str, Any]) -> probatio.Schema:
    """Return schema for volatility thresholds configuration."""
    return probatio.Schema(
        {
            probatio.Optional(
                CONF_VOLATILITY_THRESHOLD_MODERATE,
                default=float(
                    options.get(
                        CONF_VOLATILITY_THRESHOLD_MODERATE,
                        DEFAULT_VOLATILITY_THRESHOLD_MODERATE,
                    )
                ),
            ): slider(MIN_VOLATILITY_THRESHOLD_MODERATE, MAX_VOLATILITY_THRESHOLD_MODERATE, step=1.0, unit="%"),
            probatio.Optional(
                CONF_VOLATILITY_THRESHOLD_HIGH,
                default=float(
                    options.get(
                        CONF_VOLATILITY_THRESHOLD_HIGH,
                        DEFAULT_VOLATILITY_THRESHOLD_HIGH,
                    )
                ),
            ): slider(MIN_VOLATILITY_THRESHOLD_HIGH, MAX_VOLATILITY_THRESHOLD_HIGH, step=1.0, unit="%"),
            probatio.Optional(
                CONF_VOLATILITY_THRESHOLD_VERY_HIGH,
                default=float(
                    options.get(
                        CONF_VOLATILITY_THRESHOLD_VERY_HIGH,
                        DEFAULT_VOLATILITY_THRESHOLD_VERY_HIGH,
                    )
                ),
            ): slider(MIN_VOLATILITY_THRESHOLD_VERY_HIGH, MAX_VOLATILITY_THRESHOLD_VERY_HIGH, step=1.0, unit="%"),
        }
    )
