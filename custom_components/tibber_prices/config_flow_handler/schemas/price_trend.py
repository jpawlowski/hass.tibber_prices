"""Schema for the price trend option step."""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

import probatio

from custom_components.tibber_prices.config_flow_handler.schemas.selectors import slider
from custom_components.tibber_prices.const import (
    CONF_PRICE_TREND_CHANGE_CONFIRMATION,
    CONF_PRICE_TREND_MIN_PRICE_CHANGE,
    CONF_PRICE_TREND_MIN_PRICE_CHANGE_STRONGLY,
    CONF_PRICE_TREND_THRESHOLD_FALLING,
    CONF_PRICE_TREND_THRESHOLD_RISING,
    CONF_PRICE_TREND_THRESHOLD_STRONGLY_FALLING,
    CONF_PRICE_TREND_THRESHOLD_STRONGLY_RISING,
    DEFAULT_PRICE_TREND_CHANGE_CONFIRMATION,
    DEFAULT_PRICE_TREND_MIN_PRICE_CHANGE,
    DEFAULT_PRICE_TREND_MIN_PRICE_CHANGE_STRONGLY,
    DEFAULT_PRICE_TREND_THRESHOLD_FALLING,
    DEFAULT_PRICE_TREND_THRESHOLD_RISING,
    DEFAULT_PRICE_TREND_THRESHOLD_STRONGLY_FALLING,
    DEFAULT_PRICE_TREND_THRESHOLD_STRONGLY_RISING,
    MAX_PRICE_TREND_CHANGE_CONFIRMATION,
    MAX_PRICE_TREND_FALLING,
    MAX_PRICE_TREND_MIN_PRICE_CHANGE,
    MAX_PRICE_TREND_MIN_PRICE_CHANGE_STRONGLY,
    MAX_PRICE_TREND_RISING,
    MAX_PRICE_TREND_STRONGLY_FALLING,
    MAX_PRICE_TREND_STRONGLY_RISING,
    MIN_PRICE_TREND_CHANGE_CONFIRMATION,
    MIN_PRICE_TREND_FALLING,
    MIN_PRICE_TREND_MIN_PRICE_CHANGE,
    MIN_PRICE_TREND_MIN_PRICE_CHANGE_STRONGLY,
    MIN_PRICE_TREND_RISING,
    MIN_PRICE_TREND_STRONGLY_FALLING,
    MIN_PRICE_TREND_STRONGLY_RISING,
)


def get_price_trend_schema(
    options: Mapping[str, Any],
    *,
    display_factor: int = 1,
    price_unit: str = "",
) -> probatio.Schema:
    """Return schema for price trend thresholds configuration."""
    # Scale min_price_change values for display (stored in base currency, shown in display unit)
    step = 0.1 if display_factor > 1 else 0.001

    return probatio.Schema(
        {
            probatio.Optional(
                CONF_PRICE_TREND_THRESHOLD_RISING,
                default=int(
                    options.get(
                        CONF_PRICE_TREND_THRESHOLD_RISING,
                        DEFAULT_PRICE_TREND_THRESHOLD_RISING,
                    )
                ),
            ): slider(MIN_PRICE_TREND_RISING, MAX_PRICE_TREND_RISING, unit="%"),
            probatio.Optional(
                CONF_PRICE_TREND_THRESHOLD_STRONGLY_RISING,
                default=int(
                    options.get(
                        CONF_PRICE_TREND_THRESHOLD_STRONGLY_RISING,
                        DEFAULT_PRICE_TREND_THRESHOLD_STRONGLY_RISING,
                    )
                ),
            ): slider(MIN_PRICE_TREND_STRONGLY_RISING, MAX_PRICE_TREND_STRONGLY_RISING, unit="%"),
            probatio.Optional(
                CONF_PRICE_TREND_THRESHOLD_FALLING,
                default=int(
                    options.get(
                        CONF_PRICE_TREND_THRESHOLD_FALLING,
                        DEFAULT_PRICE_TREND_THRESHOLD_FALLING,
                    )
                ),
            ): slider(MIN_PRICE_TREND_FALLING, MAX_PRICE_TREND_FALLING, unit="%"),
            probatio.Optional(
                CONF_PRICE_TREND_THRESHOLD_STRONGLY_FALLING,
                default=int(
                    options.get(
                        CONF_PRICE_TREND_THRESHOLD_STRONGLY_FALLING,
                        DEFAULT_PRICE_TREND_THRESHOLD_STRONGLY_FALLING,
                    )
                ),
            ): slider(MIN_PRICE_TREND_STRONGLY_FALLING, MAX_PRICE_TREND_STRONGLY_FALLING, unit="%"),
            probatio.Optional(
                CONF_PRICE_TREND_CHANGE_CONFIRMATION,
                default=int(
                    options.get(
                        CONF_PRICE_TREND_CHANGE_CONFIRMATION,
                        DEFAULT_PRICE_TREND_CHANGE_CONFIRMATION,
                    )
                ),
            ): slider(MIN_PRICE_TREND_CHANGE_CONFIRMATION, MAX_PRICE_TREND_CHANGE_CONFIRMATION),
            probatio.Optional(
                CONF_PRICE_TREND_MIN_PRICE_CHANGE,
                default=round(
                    float(
                        options.get(
                            CONF_PRICE_TREND_MIN_PRICE_CHANGE,
                            DEFAULT_PRICE_TREND_MIN_PRICE_CHANGE,
                        )
                    )
                    * display_factor,
                    3,
                ),
            ): slider(
                MIN_PRICE_TREND_MIN_PRICE_CHANGE * display_factor,
                MAX_PRICE_TREND_MIN_PRICE_CHANGE * display_factor,
                step=step,
                unit=price_unit,
            ),
            probatio.Optional(
                CONF_PRICE_TREND_MIN_PRICE_CHANGE_STRONGLY,
                default=round(
                    float(
                        options.get(
                            CONF_PRICE_TREND_MIN_PRICE_CHANGE_STRONGLY,
                            DEFAULT_PRICE_TREND_MIN_PRICE_CHANGE_STRONGLY,
                        )
                    )
                    * display_factor,
                    3,
                ),
            ): slider(
                MIN_PRICE_TREND_MIN_PRICE_CHANGE_STRONGLY * display_factor,
                MAX_PRICE_TREND_MIN_PRICE_CHANGE_STRONGLY * display_factor,
                step=step,
                unit=price_unit,
            ),
        }
    )
