"""Schema for the peak price period option step."""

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
    CONF_ENABLE_MIN_PERIODS_PEAK,
    CONF_MIN_PERIODS_PEAK,
    CONF_PEAK_PRICE_EXTEND_TO_VERY_EXPENSIVE,
    CONF_PEAK_PRICE_FLEX,
    CONF_PEAK_PRICE_GEOMETRIC_FLEX,
    CONF_PEAK_PRICE_MAX_EXTENSION_INTERVALS,
    CONF_PEAK_PRICE_MAX_LEVEL_GAP_COUNT,
    CONF_PEAK_PRICE_MIN_DISTANCE_FROM_AVG,
    CONF_PEAK_PRICE_MIN_LEVEL,
    CONF_PEAK_PRICE_MIN_PERIOD_LENGTH,
    CONF_PEAK_PRICE_SEGMENT_FORCING,
    CONF_PEAK_PRICE_SEGMENT_MIN_PERIODS,
    CONF_RELAXATION_ATTEMPTS_PEAK,
    DEFAULT_ENABLE_MIN_PERIODS_PEAK,
    DEFAULT_MIN_PERIODS_PEAK,
    DEFAULT_PEAK_PRICE_EXTEND_TO_VERY_EXPENSIVE,
    DEFAULT_PEAK_PRICE_FLEX,
    DEFAULT_PEAK_PRICE_GEOMETRIC_FLEX,
    DEFAULT_PEAK_PRICE_MAX_EXTENSION_INTERVALS,
    DEFAULT_PEAK_PRICE_MAX_LEVEL_GAP_COUNT,
    DEFAULT_PEAK_PRICE_MIN_DISTANCE_FROM_AVG,
    DEFAULT_PEAK_PRICE_MIN_LEVEL,
    DEFAULT_PEAK_PRICE_MIN_PERIOD_LENGTH,
    DEFAULT_PEAK_PRICE_SEGMENT_FORCING,
    DEFAULT_PEAK_PRICE_SEGMENT_MIN_PERIODS,
    DEFAULT_RELAXATION_ATTEMPTS_PEAK,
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
    PEAK_PRICE_MIN_LEVEL_OPTIONS,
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


def get_peak_price_schema(
    options: Mapping[str, Any],
    overrides: ConfigOverrides | None = None,
    translations: OverrideTranslations | None = None,
) -> probatio.Schema:
    """
    Return schema for peak price period configuration with collapsible sections.

    Args:
        options: Current options from config entry
        overrides: Active runtime overrides from coordinator. Fields with active
                   overrides will be replaced with a constant placeholder.
        translations: Override translations from common section (optional)

    Returns:
        Voluptuous schema for the peak price configuration form

    """
    period_settings = options.get("period_settings", {})
    flexibility_settings = options.get("flexibility_settings", {})
    relaxation_settings = options.get("relaxation_and_target_periods", {})
    extension_settings = options.get("extension_settings", {})

    # Get current values for override display
    min_period_length = int(
        period_settings.get(CONF_PEAK_PRICE_MIN_PERIOD_LENGTH, DEFAULT_PEAK_PRICE_MIN_PERIOD_LENGTH)
    )
    max_level_gap_count = int(
        period_settings.get(CONF_PEAK_PRICE_MAX_LEVEL_GAP_COUNT, DEFAULT_PEAK_PRICE_MAX_LEVEL_GAP_COUNT)
    )
    peak_price_flex = int(flexibility_settings.get(CONF_PEAK_PRICE_FLEX, DEFAULT_PEAK_PRICE_FLEX))
    min_distance = int(
        flexibility_settings.get(CONF_PEAK_PRICE_MIN_DISTANCE_FROM_AVG, DEFAULT_PEAK_PRICE_MIN_DISTANCE_FROM_AVG)
    )
    enable_min_periods = relaxation_settings.get(CONF_ENABLE_MIN_PERIODS_PEAK, DEFAULT_ENABLE_MIN_PERIODS_PEAK)
    min_periods = int(relaxation_settings.get(CONF_MIN_PERIODS_PEAK, DEFAULT_MIN_PERIODS_PEAK))
    relaxation_attempts = int(relaxation_settings.get(CONF_RELAXATION_ATTEMPTS_PEAK, DEFAULT_RELAXATION_ATTEMPTS_PEAK))
    extend_to_very_expensive = bool(
        extension_settings.get(CONF_PEAK_PRICE_EXTEND_TO_VERY_EXPENSIVE, DEFAULT_PEAK_PRICE_EXTEND_TO_VERY_EXPENSIVE)
    )
    max_extension_intervals_peak = int(
        extension_settings.get(CONF_PEAK_PRICE_MAX_EXTENSION_INTERVALS, DEFAULT_PEAK_PRICE_MAX_EXTENSION_INTERVALS)
    )
    geometric_flex_peak = int(extension_settings.get(CONF_PEAK_PRICE_GEOMETRIC_FLEX, DEFAULT_PEAK_PRICE_GEOMETRIC_FLEX))
    segment_forcing_peak = bool(
        extension_settings.get(CONF_PEAK_PRICE_SEGMENT_FORCING, DEFAULT_PEAK_PRICE_SEGMENT_FORCING)
    )
    segment_min_periods_peak = int(
        extension_settings.get(CONF_PEAK_PRICE_SEGMENT_MIN_PERIODS, DEFAULT_PEAK_PRICE_SEGMENT_MIN_PERIODS)
    )

    # Build section schemas with optional override warnings
    period_warning = get_section_override_warning("peak_price", "period_settings", overrides, translations) or {}
    period_fields: dict[probatio.Optional | probatio.Required, Any] = {
        **period_warning,
        probatio.Optional(
            CONF_PEAK_PRICE_MIN_PERIOD_LENGTH,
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
            CONF_PEAK_PRICE_MIN_LEVEL,
            default=period_settings.get(
                CONF_PEAK_PRICE_MIN_LEVEL,
                DEFAULT_PEAK_PRICE_MIN_LEVEL,
            ),
        ): SelectSelector(
            SelectSelectorConfig(
                options=PEAK_PRICE_MIN_LEVEL_OPTIONS,
                mode=SelectSelectorMode.DROPDOWN,
                translation_key="current_interval_price_level",
            ),
        ),
        probatio.Optional(
            CONF_PEAK_PRICE_MAX_LEVEL_GAP_COUNT,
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
        get_section_override_warning("peak_price", "flexibility_settings", overrides, translations) or {}
    )
    flexibility_fields: dict[probatio.Optional | probatio.Required, Any] = {
        **flexibility_warning,
        probatio.Optional(
            CONF_PEAK_PRICE_FLEX,
            default=peak_price_flex,
        ): NumberSelector(
            NumberSelectorConfig(
                min=-50,
                max=0,
                step=1,
                unit_of_measurement="%",
                mode=NumberSelectorMode.SLIDER,
            )
        ),
        probatio.Optional(
            CONF_PEAK_PRICE_MIN_DISTANCE_FROM_AVG,
            default=min_distance,
        ): NumberSelector(
            NumberSelectorConfig(
                min=0,
                max=50,
                step=1,
                unit_of_measurement="%",
                mode=NumberSelectorMode.SLIDER,
            )
        ),
    }

    relaxation_warning = (
        get_section_override_warning("peak_price", "relaxation_and_target_periods", overrides, translations) or {}
    )
    relaxation_fields: dict[probatio.Optional | probatio.Required, Any] = {
        **relaxation_warning,
        probatio.Optional(
            CONF_ENABLE_MIN_PERIODS_PEAK,
            default=enable_min_periods,
        ): BooleanSelector(selector.BooleanSelectorConfig()),
        probatio.Optional(
            CONF_MIN_PERIODS_PEAK,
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
            CONF_RELAXATION_ATTEMPTS_PEAK,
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
                            CONF_PEAK_PRICE_EXTEND_TO_VERY_EXPENSIVE,
                            default=extend_to_very_expensive,
                        ): BooleanSelector(selector.BooleanSelectorConfig()),
                        probatio.Optional(
                            CONF_PEAK_PRICE_MAX_EXTENSION_INTERVALS,
                            default=max_extension_intervals_peak,
                        ): NumberSelector(
                            NumberSelectorConfig(
                                min=1,
                                max=MAX_EXTENSION_INTERVALS,
                                step=1,
                                mode=NumberSelectorMode.SLIDER,
                            )
                        ),
                        probatio.Optional(
                            CONF_PEAK_PRICE_GEOMETRIC_FLEX,
                            default=geometric_flex_peak,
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
                            CONF_PEAK_PRICE_SEGMENT_FORCING,
                            default=segment_forcing_peak,
                        ): BooleanSelector(selector.BooleanSelectorConfig()),
                        probatio.Optional(
                            CONF_PEAK_PRICE_SEGMENT_MIN_PERIODS,
                            default=segment_min_periods_peak,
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
