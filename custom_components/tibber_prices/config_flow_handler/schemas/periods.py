"""Schemas for the best price and peak price period option steps."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

import probatio

from custom_components.tibber_prices.config_flow_handler.schemas.overrides import (
    ConfigOverrides,
    OverrideTranslations,
    get_section_override_warning,
)
from custom_components.tibber_prices.config_flow_handler.schemas.selectors import slider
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
    CONF_ENABLE_MIN_PERIODS_PEAK,
    CONF_MIN_PERIODS_BEST,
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
    CONF_RELAXATION_ATTEMPTS_BEST,
    CONF_RELAXATION_ATTEMPTS_PEAK,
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
    DEFAULT_ENABLE_MIN_PERIODS_PEAK,
    DEFAULT_MIN_PERIODS_BEST,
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
    DEFAULT_RELAXATION_ATTEMPTS_BEST,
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
from homeassistant.helpers.selector import (
    BooleanSelector,
    BooleanSelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)


@dataclass(frozen=True, kw_only=True)
class _TibberPricesPeriodStep:
    """What differs between the best price and the peak price step."""

    step_id: str
    min_period_length_key: str
    min_period_length_default: int
    gap_count_key: str
    gap_count_default: int
    level_key: str
    level_default: str
    level_options: list[str]
    flex_key: str
    flex_default: int
    flex_range: tuple[int, int]
    distance_key: str
    distance_default: int
    distance_range: tuple[int, int]
    enable_min_periods_key: str
    enable_min_periods_default: bool
    min_periods_key: str
    min_periods_default: int
    relaxation_attempts_key: str
    relaxation_attempts_default: int
    extend_key: str
    extend_default: bool
    max_extension_key: str
    max_extension_default: int
    geometric_flex_key: str
    geometric_flex_default: int
    segment_forcing_key: str
    segment_forcing_default: bool
    segment_min_periods_key: str
    segment_min_periods_default: int


_BEST_PRICE = _TibberPricesPeriodStep(
    step_id="best_price",
    min_period_length_key=CONF_BEST_PRICE_MIN_PERIOD_LENGTH,
    min_period_length_default=DEFAULT_BEST_PRICE_MIN_PERIOD_LENGTH,
    gap_count_key=CONF_BEST_PRICE_MAX_LEVEL_GAP_COUNT,
    gap_count_default=DEFAULT_BEST_PRICE_MAX_LEVEL_GAP_COUNT,
    level_key=CONF_BEST_PRICE_MAX_LEVEL,
    level_default=DEFAULT_BEST_PRICE_MAX_LEVEL,
    level_options=BEST_PRICE_MAX_LEVEL_OPTIONS,
    flex_key=CONF_BEST_PRICE_FLEX,
    flex_default=DEFAULT_BEST_PRICE_FLEX,
    flex_range=(0, 50),
    distance_key=CONF_BEST_PRICE_MIN_DISTANCE_FROM_AVG,
    distance_default=DEFAULT_BEST_PRICE_MIN_DISTANCE_FROM_AVG,
    distance_range=(-50, 0),
    enable_min_periods_key=CONF_ENABLE_MIN_PERIODS_BEST,
    enable_min_periods_default=DEFAULT_ENABLE_MIN_PERIODS_BEST,
    min_periods_key=CONF_MIN_PERIODS_BEST,
    min_periods_default=DEFAULT_MIN_PERIODS_BEST,
    relaxation_attempts_key=CONF_RELAXATION_ATTEMPTS_BEST,
    relaxation_attempts_default=DEFAULT_RELAXATION_ATTEMPTS_BEST,
    extend_key=CONF_BEST_PRICE_EXTEND_TO_VERY_CHEAP,
    extend_default=DEFAULT_BEST_PRICE_EXTEND_TO_VERY_CHEAP,
    max_extension_key=CONF_BEST_PRICE_MAX_EXTENSION_INTERVALS,
    max_extension_default=DEFAULT_BEST_PRICE_MAX_EXTENSION_INTERVALS,
    geometric_flex_key=CONF_BEST_PRICE_GEOMETRIC_FLEX,
    geometric_flex_default=DEFAULT_BEST_PRICE_GEOMETRIC_FLEX,
    segment_forcing_key=CONF_BEST_PRICE_SEGMENT_FORCING,
    segment_forcing_default=DEFAULT_BEST_PRICE_SEGMENT_FORCING,
    segment_min_periods_key=CONF_BEST_PRICE_SEGMENT_MIN_PERIODS,
    segment_min_periods_default=DEFAULT_BEST_PRICE_SEGMENT_MIN_PERIODS,
)

_PEAK_PRICE = _TibberPricesPeriodStep(
    step_id="peak_price",
    min_period_length_key=CONF_PEAK_PRICE_MIN_PERIOD_LENGTH,
    min_period_length_default=DEFAULT_PEAK_PRICE_MIN_PERIOD_LENGTH,
    gap_count_key=CONF_PEAK_PRICE_MAX_LEVEL_GAP_COUNT,
    gap_count_default=DEFAULT_PEAK_PRICE_MAX_LEVEL_GAP_COUNT,
    level_key=CONF_PEAK_PRICE_MIN_LEVEL,
    level_default=DEFAULT_PEAK_PRICE_MIN_LEVEL,
    level_options=PEAK_PRICE_MIN_LEVEL_OPTIONS,
    flex_key=CONF_PEAK_PRICE_FLEX,
    flex_default=DEFAULT_PEAK_PRICE_FLEX,
    flex_range=(-50, 0),
    distance_key=CONF_PEAK_PRICE_MIN_DISTANCE_FROM_AVG,
    distance_default=DEFAULT_PEAK_PRICE_MIN_DISTANCE_FROM_AVG,
    distance_range=(0, 50),
    enable_min_periods_key=CONF_ENABLE_MIN_PERIODS_PEAK,
    enable_min_periods_default=DEFAULT_ENABLE_MIN_PERIODS_PEAK,
    min_periods_key=CONF_MIN_PERIODS_PEAK,
    min_periods_default=DEFAULT_MIN_PERIODS_PEAK,
    relaxation_attempts_key=CONF_RELAXATION_ATTEMPTS_PEAK,
    relaxation_attempts_default=DEFAULT_RELAXATION_ATTEMPTS_PEAK,
    extend_key=CONF_PEAK_PRICE_EXTEND_TO_VERY_EXPENSIVE,
    extend_default=DEFAULT_PEAK_PRICE_EXTEND_TO_VERY_EXPENSIVE,
    max_extension_key=CONF_PEAK_PRICE_MAX_EXTENSION_INTERVALS,
    max_extension_default=DEFAULT_PEAK_PRICE_MAX_EXTENSION_INTERVALS,
    geometric_flex_key=CONF_PEAK_PRICE_GEOMETRIC_FLEX,
    geometric_flex_default=DEFAULT_PEAK_PRICE_GEOMETRIC_FLEX,
    segment_forcing_key=CONF_PEAK_PRICE_SEGMENT_FORCING,
    segment_forcing_default=DEFAULT_PEAK_PRICE_SEGMENT_FORCING,
    segment_min_periods_key=CONF_PEAK_PRICE_SEGMENT_MIN_PERIODS,
    segment_min_periods_default=DEFAULT_PEAK_PRICE_SEGMENT_MIN_PERIODS,
)


def _period_schema(
    spec: _TibberPricesPeriodStep,
    options: Mapping[str, Any],
    overrides: ConfigOverrides | None,
    translations: OverrideTranslations | None,
) -> probatio.Schema:
    """Build one period step with its four sections."""
    period_settings = options.get("period_settings", {})
    flexibility_settings = options.get("flexibility_settings", {})
    relaxation_settings = options.get("relaxation_and_target_periods", {})
    extension_settings = options.get("extension_settings", {})

    # Get current values for override display
    min_period_length = int(period_settings.get(spec.min_period_length_key, spec.min_period_length_default))
    max_level_gap_count = int(period_settings.get(spec.gap_count_key, spec.gap_count_default))
    flex = int(flexibility_settings.get(spec.flex_key, spec.flex_default))
    min_distance = int(flexibility_settings.get(spec.distance_key, spec.distance_default))
    enable_min_periods = relaxation_settings.get(spec.enable_min_periods_key, spec.enable_min_periods_default)
    min_periods = int(relaxation_settings.get(spec.min_periods_key, spec.min_periods_default))
    relaxation_attempts = int(relaxation_settings.get(spec.relaxation_attempts_key, spec.relaxation_attempts_default))
    extend = bool(extension_settings.get(spec.extend_key, spec.extend_default))
    max_extension_intervals = int(extension_settings.get(spec.max_extension_key, spec.max_extension_default))
    geometric_flex = int(extension_settings.get(spec.geometric_flex_key, spec.geometric_flex_default))
    segment_forcing = bool(extension_settings.get(spec.segment_forcing_key, spec.segment_forcing_default))
    segment_min_periods = int(extension_settings.get(spec.segment_min_periods_key, spec.segment_min_periods_default))

    # Build section schemas with optional override warnings
    period_warning = get_section_override_warning(spec.step_id, "period_settings", overrides, translations) or {}
    period_fields: dict[probatio.Optional | probatio.Required, Any] = {
        **period_warning,
        probatio.Optional(
            spec.min_period_length_key,
            default=min_period_length,
        ): slider(MIN_PERIOD_LENGTH, MAX_MIN_PERIOD_LENGTH, step=15, unit="min"),
        probatio.Optional(
            spec.level_key,
            default=period_settings.get(
                spec.level_key,
                spec.level_default,
            ),
        ): SelectSelector(
            SelectSelectorConfig(
                options=spec.level_options,
                mode=SelectSelectorMode.DROPDOWN,
                translation_key="current_interval_price_level",
            ),
        ),
        probatio.Optional(
            spec.gap_count_key,
            default=max_level_gap_count,
        ): slider(MIN_GAP_COUNT, MAX_GAP_COUNT),
    }

    flexibility_warning = (
        get_section_override_warning(spec.step_id, "flexibility_settings", overrides, translations) or {}
    )
    flexibility_fields: dict[probatio.Optional | probatio.Required, Any] = {
        **flexibility_warning,
        probatio.Optional(
            spec.flex_key,
            default=flex,
        ): slider(*spec.flex_range, unit="%"),
        probatio.Optional(
            spec.distance_key,
            default=min_distance,
        ): slider(*spec.distance_range, unit="%"),
    }

    relaxation_warning = (
        get_section_override_warning(spec.step_id, "relaxation_and_target_periods", overrides, translations) or {}
    )
    relaxation_fields: dict[probatio.Optional | probatio.Required, Any] = {
        **relaxation_warning,
        probatio.Optional(
            spec.enable_min_periods_key,
            default=enable_min_periods,
        ): BooleanSelector(BooleanSelectorConfig()),
        probatio.Optional(
            spec.min_periods_key,
            default=min_periods,
        ): slider(1, MAX_MIN_PERIODS),
        probatio.Optional(
            spec.relaxation_attempts_key,
            default=relaxation_attempts,
        ): slider(MIN_RELAXATION_ATTEMPTS, MAX_RELAXATION_ATTEMPTS),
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
                            spec.extend_key,
                            default=extend,
                        ): BooleanSelector(BooleanSelectorConfig()),
                        probatio.Optional(
                            spec.max_extension_key,
                            default=max_extension_intervals,
                        ): slider(1, MAX_EXTENSION_INTERVALS),
                        probatio.Optional(
                            spec.geometric_flex_key,
                            default=geometric_flex,
                        ): slider(0, MAX_GEOMETRIC_FLEX, unit="%"),
                        probatio.Optional(
                            spec.segment_forcing_key,
                            default=segment_forcing,
                        ): BooleanSelector(BooleanSelectorConfig()),
                        probatio.Optional(
                            spec.segment_min_periods_key,
                            default=segment_min_periods,
                        ): slider(1, MAX_SEGMENT_MIN_PERIODS),
                    }
                ),
                {"collapsed": True},
            ),
        }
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
        Schema for the best price configuration form

    """
    return _period_schema(_BEST_PRICE, options, overrides, translations)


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
        Schema for the peak price configuration form

    """
    return _period_schema(_PEAK_PRICE, options, overrides, translations)
