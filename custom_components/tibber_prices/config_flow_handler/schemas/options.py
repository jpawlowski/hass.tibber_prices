"""Schemas for the general, display, chart data export and reset option steps."""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

import probatio

from custom_components.tibber_prices.const import (
    CONF_AVERAGE_SENSOR_DISPLAY,
    CONF_CURRENCY_DISPLAY_MODE,
    CONF_EXTENDED_DESCRIPTIONS,
    DEFAULT_AVERAGE_SENSOR_DISPLAY,
    DEFAULT_EXTENDED_DESCRIPTIONS,
    DISPLAY_MODE_BASE,
    DISPLAY_MODE_SUBUNIT,
    get_default_currency_display,
)
from custom_components.tibber_prices.utils.blueprints import APPLIANCE_BLUEPRINTS
from homeassistant.helpers.selector import BooleanSelector, SelectSelector, SelectSelectorConfig, SelectSelectorMode


def get_options_init_schema(options: Mapping[str, Any]) -> probatio.Schema:
    """Return schema for options init step (general settings)."""
    return probatio.Schema(
        {
            probatio.Optional(
                CONF_EXTENDED_DESCRIPTIONS,
                default=options.get(CONF_EXTENDED_DESCRIPTIONS, DEFAULT_EXTENDED_DESCRIPTIONS),
            ): BooleanSelector(),
            probatio.Optional(
                CONF_AVERAGE_SENSOR_DISPLAY,
                default=str(
                    options.get(
                        CONF_AVERAGE_SENSOR_DISPLAY,
                        DEFAULT_AVERAGE_SENSOR_DISPLAY,
                    )
                ),
            ): SelectSelector(
                SelectSelectorConfig(
                    options=["median", "mean"],
                    mode=SelectSelectorMode.DROPDOWN,
                    translation_key="average_sensor_display",
                ),
            ),
        }
    )


def get_display_settings_schema(options: Mapping[str, Any], currency_code: str | None) -> probatio.Schema:
    """Return schema for display settings configuration."""
    default_display_mode = get_default_currency_display(currency_code)

    return probatio.Schema(
        {
            probatio.Optional(
                CONF_CURRENCY_DISPLAY_MODE,
                default=str(
                    options.get(
                        CONF_CURRENCY_DISPLAY_MODE,
                        default_display_mode,
                    )
                ),
            ): SelectSelector(
                SelectSelectorConfig(
                    options=[DISPLAY_MODE_BASE, DISPLAY_MODE_SUBUNIT],
                    mode=SelectSelectorMode.DROPDOWN,
                    translation_key="currency_display_mode",
                ),
            ),
        }
    )


def get_chart_data_export_schema() -> probatio.Schema:
    """Return schema for chart data export info page (no input fields)."""
    # Empty schema - this is just an info page now
    return probatio.Schema({})


def get_blueprints_schema(selected: list[str]) -> probatio.Schema:
    """Return schema for the selection of the installed blueprints."""
    return probatio.Schema(
        {
            # Not a default: an emptied list would fall back to it.
            probatio.Optional("blueprints", description={"suggested_value": selected}): SelectSelector(
                SelectSelectorConfig(
                    options=list(APPLIANCE_BLUEPRINTS),
                    multiple=True,
                    mode=SelectSelectorMode.LIST,
                    translation_key="blueprints",
                ),
            ),
        }
    )


def get_reset_to_defaults_schema() -> probatio.Schema:
    """Return schema for reset to defaults confirmation step."""
    return probatio.Schema(
        {
            probatio.Required("confirm_reset", default=False): BooleanSelector(),
        }
    )
