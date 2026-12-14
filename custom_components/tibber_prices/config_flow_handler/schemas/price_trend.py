"""Schema for the price trend option step."""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

import probatio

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
from homeassistant.helpers.selector import NumberSelector, NumberSelectorConfig, NumberSelectorMode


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
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_PRICE_TREND_RISING,
                    max=MAX_PRICE_TREND_RISING,
                    step=1,
                    unit_of_measurement="%",
                    mode=NumberSelectorMode.SLIDER,
                ),
            ),
            probatio.Optional(
                CONF_PRICE_TREND_THRESHOLD_STRONGLY_RISING,
                default=int(
                    options.get(
                        CONF_PRICE_TREND_THRESHOLD_STRONGLY_RISING,
                        DEFAULT_PRICE_TREND_THRESHOLD_STRONGLY_RISING,
                    )
                ),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_PRICE_TREND_STRONGLY_RISING,
                    max=MAX_PRICE_TREND_STRONGLY_RISING,
                    step=1,
                    unit_of_measurement="%",
                    mode=NumberSelectorMode.SLIDER,
                ),
            ),
            probatio.Optional(
                CONF_PRICE_TREND_THRESHOLD_FALLING,
                default=int(
                    options.get(
                        CONF_PRICE_TREND_THRESHOLD_FALLING,
                        DEFAULT_PRICE_TREND_THRESHOLD_FALLING,
                    )
                ),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_PRICE_TREND_FALLING,
                    max=MAX_PRICE_TREND_FALLING,
                    step=1,
                    unit_of_measurement="%",
                    mode=NumberSelectorMode.SLIDER,
                ),
            ),
            probatio.Optional(
                CONF_PRICE_TREND_THRESHOLD_STRONGLY_FALLING,
                default=int(
                    options.get(
                        CONF_PRICE_TREND_THRESHOLD_STRONGLY_FALLING,
                        DEFAULT_PRICE_TREND_THRESHOLD_STRONGLY_FALLING,
                    )
                ),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_PRICE_TREND_STRONGLY_FALLING,
                    max=MAX_PRICE_TREND_STRONGLY_FALLING,
                    step=1,
                    unit_of_measurement="%",
                    mode=NumberSelectorMode.SLIDER,
                ),
            ),
            probatio.Optional(
                CONF_PRICE_TREND_CHANGE_CONFIRMATION,
                default=int(
                    options.get(
                        CONF_PRICE_TREND_CHANGE_CONFIRMATION,
                        DEFAULT_PRICE_TREND_CHANGE_CONFIRMATION,
                    )
                ),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_PRICE_TREND_CHANGE_CONFIRMATION,
                    max=MAX_PRICE_TREND_CHANGE_CONFIRMATION,
                    step=1,
                    mode=NumberSelectorMode.SLIDER,
                ),
            ),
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
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_PRICE_TREND_MIN_PRICE_CHANGE * display_factor,
                    max=MAX_PRICE_TREND_MIN_PRICE_CHANGE * display_factor,
                    step=step,
                    unit_of_measurement=price_unit,
                    mode=NumberSelectorMode.SLIDER,
                ),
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
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_PRICE_TREND_MIN_PRICE_CHANGE_STRONGLY * display_factor,
                    max=MAX_PRICE_TREND_MIN_PRICE_CHANGE_STRONGLY * display_factor,
                    step=step,
                    unit_of_measurement=price_unit,
                    mode=NumberSelectorMode.SLIDER,
                ),
            ),
        }
    )
