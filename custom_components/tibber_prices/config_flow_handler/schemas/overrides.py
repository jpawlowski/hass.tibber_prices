"""Runtime override detection and warnings for the period option steps."""

from typing import Any

import probatio

from custom_components.tibber_prices.const import (
    CONF_BEST_PRICE_FLEX,
    CONF_BEST_PRICE_MAX_LEVEL_GAP_COUNT,
    CONF_BEST_PRICE_MIN_DISTANCE_FROM_AVG,
    CONF_BEST_PRICE_MIN_PERIOD_LENGTH,
    CONF_ENABLE_MIN_PERIODS_BEST,
    CONF_ENABLE_MIN_PERIODS_PEAK,
    CONF_MIN_PERIODS_BEST,
    CONF_MIN_PERIODS_PEAK,
    CONF_PEAK_PRICE_FLEX,
    CONF_PEAK_PRICE_MAX_LEVEL_GAP_COUNT,
    CONF_PEAK_PRICE_MIN_DISTANCE_FROM_AVG,
    CONF_PEAK_PRICE_MIN_PERIOD_LENGTH,
    CONF_RELAXATION_ATTEMPTS_BEST,
    CONF_RELAXATION_ATTEMPTS_PEAK,
)
from homeassistant.helpers.selector import ConstantSelector, ConstantSelectorConfig

# Type alias for config override structure: {section: {config_key: value}}
ConfigOverrides = dict[str, dict[str, Any]]


def is_field_overridden(
    config_key: str,
    config_section: str,
    overrides: ConfigOverrides | None,
) -> bool:
    """
    Check if a config field has an active runtime override.

    Args:
        config_key: The configuration key to check (e.g., "best_price_flex")
        config_section: Unused, kept for API compatibility
        overrides: Dictionary of active overrides (with "_enabled" key)

    Returns:
        True if this field is being overridden by a config entity, False otherwise

    """
    if overrides is None:
        return False
    # Check if key is in the _enabled section (from entity registry check)
    return config_key in overrides.get("_enabled", {})


# Override translations structure from common section
# This will be loaded at runtime and passed to schema functions
OverrideTranslations = dict[str, Any]  # Type alias


# Fallback labels when translations not available
# Used only as fallback - translations should be loaded from common.override_field_labels
DEFAULT_FIELD_LABELS: dict[str, str] = {
    # Best Price
    CONF_BEST_PRICE_MIN_PERIOD_LENGTH: "Minimum Period Length",
    CONF_BEST_PRICE_MAX_LEVEL_GAP_COUNT: "Gap Tolerance",
    CONF_BEST_PRICE_FLEX: "Flexibility",
    CONF_BEST_PRICE_MIN_DISTANCE_FROM_AVG: "Minimum Distance",
    CONF_ENABLE_MIN_PERIODS_BEST: "Achieve Minimum Count",
    CONF_MIN_PERIODS_BEST: "Minimum Periods",
    CONF_RELAXATION_ATTEMPTS_BEST: "Relaxation Attempts",
    # Peak Price
    CONF_PEAK_PRICE_MIN_PERIOD_LENGTH: "Minimum Period Length",
    CONF_PEAK_PRICE_MAX_LEVEL_GAP_COUNT: "Gap Tolerance",
    CONF_PEAK_PRICE_FLEX: "Flexibility",
    CONF_PEAK_PRICE_MIN_DISTANCE_FROM_AVG: "Minimum Distance",
    CONF_ENABLE_MIN_PERIODS_PEAK: "Achieve Minimum Count",
    CONF_MIN_PERIODS_PEAK: "Minimum Periods",
    CONF_RELAXATION_ATTEMPTS_PEAK: "Relaxation Attempts",
}


# Section to config keys mapping for override detection
SECTION_CONFIG_KEYS: dict[str, dict[str, list[str]]] = {
    "best_price": {
        "period_settings": [
            CONF_BEST_PRICE_MIN_PERIOD_LENGTH,
            CONF_BEST_PRICE_MAX_LEVEL_GAP_COUNT,
        ],
        "flexibility_settings": [
            CONF_BEST_PRICE_FLEX,
            CONF_BEST_PRICE_MIN_DISTANCE_FROM_AVG,
        ],
        "relaxation_and_target_periods": [
            CONF_ENABLE_MIN_PERIODS_BEST,
            CONF_MIN_PERIODS_BEST,
            CONF_RELAXATION_ATTEMPTS_BEST,
        ],
    },
    "peak_price": {
        "period_settings": [
            CONF_PEAK_PRICE_MIN_PERIOD_LENGTH,
            CONF_PEAK_PRICE_MAX_LEVEL_GAP_COUNT,
        ],
        "flexibility_settings": [
            CONF_PEAK_PRICE_FLEX,
            CONF_PEAK_PRICE_MIN_DISTANCE_FROM_AVG,
        ],
        "relaxation_and_target_periods": [
            CONF_ENABLE_MIN_PERIODS_PEAK,
            CONF_MIN_PERIODS_PEAK,
            CONF_RELAXATION_ATTEMPTS_PEAK,
        ],
    },
}


def get_section_override_warning(
    step_id: str,
    section_id: str,
    overrides: ConfigOverrides | None,
    translations: OverrideTranslations | None = None,
) -> dict[probatio.Optional, ConstantSelector] | None:
    """
    Return a warning constant selector if any fields in the section are overridden.

    Args:
        step_id: The step ID (best_price or peak_price)
        section_id: The section ID within the step
        overrides: Active runtime overrides from coordinator
        translations: Override translations from common section (optional)

    Returns:
        Dict with override warning selector if any fields overridden, None otherwise

    """
    if not overrides:
        return None

    section_keys = SECTION_CONFIG_KEYS.get(step_id, {}).get(section_id, [])
    overridden_fields = []

    for config_key in section_keys:
        if is_field_overridden(config_key, section_id, overrides):
            # Try to get translated label from flat keys, fallback to DEFAULT_FIELD_LABELS
            translation_key = f"override_field_label_{config_key}"
            label = (translations.get(translation_key) if translations else None) or DEFAULT_FIELD_LABELS.get(
                config_key, config_key
            )
            overridden_fields.append(label)

    if not overridden_fields:
        return None

    # Get translated "and" connector or use fallback
    and_connector = " and "
    if translations and "override_warning_and" in translations:
        and_connector = f" {translations['override_warning_and']} "

    # Build warning message with list of overridden fields
    if len(overridden_fields) == 1:
        fields_text = overridden_fields[0]
    else:
        fields_text = ", ".join(overridden_fields[:-1]) + and_connector + overridden_fields[-1]

    # Get translated warning template or use fallback
    warning_template = "⚠️ {fields} controlled by config entity"
    if translations and "override_warning_template" in translations:
        warning_template = translations["override_warning_template"]

    return {
        probatio.Optional("_override_warning"): ConstantSelector(
            ConstantSelectorConfig(
                value=True,
                label=warning_template.format(fields=fields_text),
            )
        ),
    }
