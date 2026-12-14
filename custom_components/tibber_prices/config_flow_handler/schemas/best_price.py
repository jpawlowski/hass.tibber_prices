"""Schema for the best price period option step."""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

import probatio

from custom_components.tibber_prices.config_flow_handler.schemas.overrides import (
    ConfigOverrides,
    OverrideTranslations,
    get_section_override_warning,
)
from custom_components.tibber_prices.const import (
    BEST_PRICE_MAX_LEVEL_OPTIONS,
    CONF_BEST_PRICE_EXTEND_TO_VERY_CHEAP,
    CONF_BEST_PRICE_FLEX,
    CONF_BEST_PRICE_GEOMETRIC_FLEX,
    CONF_BEST_PRICE_MAX_EXTENSION_INTERVALS,
    CONF_BEST_PRICE_MAX_LEVEL,
    CONF_BEST_PRICE_MAX_LEVEL_GAP_COUNT,
    CONF_BEST_PRICE_MIN_DISTANCE_FROM_AVG,
    CONF_BEST_PRICE_MIN_PERIOD_LENGTH,
    CONF_BEST_PRICE_SEGMENT_FORCING,
    CONF_BEST_PRICE_SEGMENT_MIN_PERIODS,
    CONF_ENABLE_MIN_PERIODS_BEST,
    CONF_MIN_PERIODS_BEST,
    CONF_RELAXATION_ATTEMPTS_BEST,
    DEFAULT_BEST_PRICE_EXTEND_TO_VERY_CHEAP,
    DEFAULT_BEST_PRICE_FLEX,
    DEFAULT_BEST_PRICE_GEOMETRIC_FLEX,
    DEFAULT_BEST_PRICE_MAX_EXTENSION_INTERVALS,
    DEFAULT_BEST_PRICE_MAX_LEVEL,
    DEFAULT_BEST_PRICE_MAX_LEVEL_GAP_COUNT,
    DEFAULT_BEST_PRICE_MIN_DISTANCE_FROM_AVG,
    DEFAULT_BEST_PRICE_MIN_PERIOD_LENGTH,
    DEFAULT_BEST_PRICE_SEGMENT_FORCING,
    DEFAULT_BEST_PRICE_SEGMENT_MIN_PERIODS,
    DEFAULT_ENABLE_MIN_PERIODS_BEST,
    DEFAULT_MIN_PERIODS_BEST,
    DEFAULT_RELAXATION_ATTEMPTS_BEST,
    MAX_EXTENSION_INTERVALS,
    MAX_GAP_COUNT,
    MAX_GEOMETRIC_FLEX,
    MAX_MIN_PERIOD_LENGTH,
    MAX_MIN_PERIODS,
    MAX_RELAXATION_ATTEMPTS,
    MAX_SEGMENT_MIN_PERIODS,
    MIN_GAP_COUNT,
    MIN_PERIOD_LENGTH,
    MIN_RELAXATION_ATTEMPTS,
)
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)


def get_best_price_schema(
    options: Mapping[str, Any],
    overrides: ConfigOverrides | None = None,
    translations: OverrideTranslations | None = None,
) -> probatio.Schema:
    """
    Return schema for best price period configuration with collapsible sections.

    Args:
        options: Current options from config entry
        overrides: Active runtime overrides from coordinator. Fields with active
                   overrides will be replaced with a constant placeholder.
        translations: Override translations from common section (optional)

    Returns:
        Voluptuous schema for the best price configuration form

    """
    period_settings = options.get("period_settings", {})
    flexibility_settings = options.get("flexibility_settings", {})
    relaxation_settings = options.get("relaxation_and_target_periods", {})
    extension_settings = options.get("extension_settings", {})

    # Get current values for override display
    min_period_length = int(
        period_settings.get(CONF_BEST_PRICE_MIN_PERIOD_LENGTH, DEFAULT_BEST_PRICE_MIN_PERIOD_LENGTH)
    )
    max_level_gap_count = int(
        period_settings.get(CONF_BEST_PRICE_MAX_LEVEL_GAP_COUNT, DEFAULT_BEST_PRICE_MAX_LEVEL_GAP_COUNT)
    )
    best_price_flex = int(flexibility_settings.get(CONF_BEST_PRICE_FLEX, DEFAULT_BEST_PRICE_FLEX))
    min_distance = int(
        flexibility_settings.get(CONF_BEST_PRICE_MIN_DISTANCE_FROM_AVG, DEFAULT_BEST_PRICE_MIN_DISTANCE_FROM_AVG)
    )
    enable_min_periods = relaxation_settings.get(CONF_ENABLE_MIN_PERIODS_BEST, DEFAULT_ENABLE_MIN_PERIODS_BEST)
    min_periods = int(relaxation_settings.get(CONF_MIN_PERIODS_BEST, DEFAULT_MIN_PERIODS_BEST))
    relaxation_attempts = int(relaxation_settings.get(CONF_RELAXATION_ATTEMPTS_BEST, DEFAULT_RELAXATION_ATTEMPTS_BEST))
    extend_to_very_cheap = bool(
        extension_settings.get(CONF_BEST_PRICE_EXTEND_TO_VERY_CHEAP, DEFAULT_BEST_PRICE_EXTEND_TO_VERY_CHEAP)
    )
    max_extension_intervals_best = int(
        extension_settings.get(CONF_BEST_PRICE_MAX_EXTENSION_INTERVALS, DEFAULT_BEST_PRICE_MAX_EXTENSION_INTERVALS)
    )
    geometric_flex_best = int(extension_settings.get(CONF_BEST_PRICE_GEOMETRIC_FLEX, DEFAULT_BEST_PRICE_GEOMETRIC_FLEX))
    segment_forcing_best = bool(
        extension_settings.get(CONF_BEST_PRICE_SEGMENT_FORCING, DEFAULT_BEST_PRICE_SEGMENT_FORCING)
    )
    segment_min_periods_best = int(
        extension_settings.get(CONF_BEST_PRICE_SEGMENT_MIN_PERIODS, DEFAULT_BEST_PRICE_SEGMENT_MIN_PERIODS)
    )

    # Build section schemas with optional override warnings
    period_warning = get_section_override_warning("best_price", "period_settings", overrides, translations) or {}
    period_fields: dict[probatio.Optional | probatio.Required, Any] = {
        **period_warning,
        probatio.Optional(
            CONF_BEST_PRICE_MIN_PERIOD_LENGTH,
            default=min_period_length,
        ): NumberSelector(
            NumberSelectorConfig(
                min=MIN_PERIOD_LENGTH,
                max=MAX_MIN_PERIOD_LENGTH,
                step=15,
                unit_of_measurement="min",
                mode=NumberSelectorMode.SLIDER,
            )
        ),
        probatio.Optional(
            CONF_BEST_PRICE_MAX_LEVEL,
            default=period_settings.get(
                CONF_BEST_PRICE_MAX_LEVEL,
                DEFAULT_BEST_PRICE_MAX_LEVEL,
            ),
        ): SelectSelector(
            SelectSelectorConfig(
                options=BEST_PRICE_MAX_LEVEL_OPTIONS,
                mode=SelectSelectorMode.DROPDOWN,
                translation_key="current_interval_price_level",
            ),
        ),
        probatio.Optional(
            CONF_BEST_PRICE_MAX_LEVEL_GAP_COUNT,
            default=max_level_gap_count,
        ): NumberSelector(
            NumberSelectorConfig(
                min=MIN_GAP_COUNT,
                max=MAX_GAP_COUNT,
                step=1,
                mode=NumberSelectorMode.SLIDER,
            )
        ),
    }

    flexibility_warning = (
        get_section_override_warning("best_price", "flexibility_settings", overrides, translations) or {}
    )
    flexibility_fields: dict[probatio.Optional | probatio.Required, Any] = {
        **flexibility_warning,
        probatio.Optional(
            CONF_BEST_PRICE_FLEX,
            default=best_price_flex,
        ): NumberSelector(
            NumberSelectorConfig(
                min=0,
                max=50,
                step=1,
                unit_of_measurement="%",
                mode=NumberSelectorMode.SLIDER,
            )
        ),
        probatio.Optional(
            CONF_BEST_PRICE_MIN_DISTANCE_FROM_AVG,
            default=min_distance,
        ): NumberSelector(
            NumberSelectorConfig(
                min=-50,
                max=0,
                step=1,
                unit_of_measurement="%",
                mode=NumberSelectorMode.SLIDER,
            )
        ),
    }

    relaxation_warning = (
        get_section_override_warning("best_price", "relaxation_and_target_periods", overrides, translations) or {}
    )
    relaxation_fields: dict[probatio.Optional | probatio.Required, Any] = {
        **relaxation_warning,
        probatio.Optional(
            CONF_ENABLE_MIN_PERIODS_BEST,
            default=enable_min_periods,
        ): BooleanSelector(selector.BooleanSelectorConfig()),
        probatio.Optional(
            CONF_MIN_PERIODS_BEST,
            default=min_periods,
        ): NumberSelector(
            NumberSelectorConfig(
                min=1,
                max=MAX_MIN_PERIODS,
                step=1,
                mode=NumberSelectorMode.SLIDER,
            )
        ),
        probatio.Optional(
            CONF_RELAXATION_ATTEMPTS_BEST,
            default=relaxation_attempts,
        ): NumberSelector(
            NumberSelectorConfig(
                min=MIN_RELAXATION_ATTEMPTS,
                max=MAX_RELAXATION_ATTEMPTS,
                step=1,
                mode=NumberSelectorMode.SLIDER,
            )
        ),
    }

    return probatio.Schema(
        {
            probatio.Required("period_settings"): section(
                probatio.Schema(period_fields),
                {"collapsed": False},
            ),
            probatio.Required("flexibility_settings"): section(
                probatio.Schema(flexibility_fields),
                {"collapsed": True},
            ),
            probatio.Required("relaxation_and_target_periods"): section(
                probatio.Schema(relaxation_fields),
                {"collapsed": True},
            ),
            probatio.Required("extension_settings"): section(
                probatio.Schema(
                    {
                        probatio.Optional(
                            CONF_BEST_PRICE_EXTEND_TO_VERY_CHEAP,
                            default=extend_to_very_cheap,
                        ): BooleanSelector(selector.BooleanSelectorConfig()),
                        probatio.Optional(
                            CONF_BEST_PRICE_MAX_EXTENSION_INTERVALS,
                            default=max_extension_intervals_best,
                        ): NumberSelector(
                            NumberSelectorConfig(
                                min=1,
                                max=MAX_EXTENSION_INTERVALS,
                                step=1,
                                mode=NumberSelectorMode.SLIDER,
                            )
                        ),
                        probatio.Optional(
                            CONF_BEST_PRICE_GEOMETRIC_FLEX,
                            default=geometric_flex_best,
                        ): NumberSelector(
                            NumberSelectorConfig(
                                min=0,
                                max=MAX_GEOMETRIC_FLEX,
                                step=1,
                                unit_of_measurement="%",
                                mode=NumberSelectorMode.SLIDER,
                            )
                        ),
                        probatio.Optional(
                            CONF_BEST_PRICE_SEGMENT_FORCING,
                            default=segment_forcing_best,
                        ): BooleanSelector(selector.BooleanSelectorConfig()),
                        probatio.Optional(
                            CONF_BEST_PRICE_SEGMENT_MIN_PERIODS,
                            default=segment_min_periods_best,
                        ): NumberSelector(
                            NumberSelectorConfig(
                                min=1,
                                max=MAX_SEGMENT_MIN_PERIODS,
                                step=1,
                                mode=NumberSelectorMode.SLIDER,
                            )
                        ),
                    }
                ),
                {"collapsed": True},
            ),
        }
    )
