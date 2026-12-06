"""Chart data export functionality for Tibber Prices sensors."""

from typing import TYPE_CHECKING, Any

import probatio

from custom_components.tibber_prices.const import DATA_CHART_CONFIG, DOMAIN
from custom_components.tibber_prices.utils.chart_data import (
    ATTR_ENTRY_ID,
    build_chartdata_response,
    validate_chartdata_params,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import service

if TYPE_CHECKING:
    from datetime import datetime

    from custom_components.tibber_prices.coordinator import TibberPricesDataUpdateCoordinator
    from custom_components.tibber_prices.data import TibberPricesConfigEntry
    from homeassistant.core import HomeAssistant


def chart_data_params(hass: HomeAssistant, config_entry: TibberPricesConfigEntry) -> dict[str, Any]:
    """Return the get_chartdata parameters of the chart_data_export sensor, with any deprecated chart_export settings."""
    return {
        **hass.data.get(DOMAIN, {}).get(DATA_CHART_CONFIG, {}),
        "entry_id": config_entry.entry_id,
        "metadata": "none",
    }


def build_chart_response(
    hass: HomeAssistant,
    coordinator: TibberPricesDataUpdateCoordinator,
    params: dict[str, Any],
) -> tuple[dict | None, str | None]:
    """
    Build the get_chartdata response a chart sensor shows.

    Returns:
        (response, None) on success, (None, error_message) when the parameters are invalid, the
        coordinator data has an unexpected shape, or the response cannot be built.

    """
    try:
        data = validate_chartdata_params(params)
        entry = service.async_get_config_entry(hass, DOMAIN, data[ATTR_ENTRY_ID])
        response = build_chartdata_response(entry.runtime_data.coordinator, data)
    except (HomeAssistantError, probatio.Invalid, KeyError, TypeError, ValueError) as err:
        coordinator.logger.error("Chart sensor could not build its data: %s", err)
        return None, str(err)
    else:
        return response, None


def get_chart_data_state(
    chart_data_response: dict | None,
    chart_data_error: str | None,
) -> str | None:
    """
    Return state for chart_data_export sensor.

    Args:
        chart_data_response: Last service response (or None)
        chart_data_error: Last error message (or None)

    Returns:
        "error" if error occurred
        "ready" if data available
        "pending" if no data yet

    """
    if chart_data_error:
        return "error"
    if chart_data_response:
        return "ready"
    return "pending"


def build_chart_data_attributes(
    chart_data_response: dict | None,
    chart_data_last_update: datetime | None,
    chart_data_error: str | None,
    currency: str | None = None,
) -> dict[str, object] | None:
    """
    Return chart data from last service call as attributes with metadata.

    Attribute order: timestamp, error (if any), currency (if known), service data (at the end).

    Args:
        chart_data_response: Last service response
        chart_data_last_update: Timestamp of last update
        chart_data_error: Error message if service call failed
        currency: ISO currency code of the home (e.g. "EUR"). Exposed so consumers that read
            sensor attributes (such as tibber-graph) do not have to guess the currency.

    Returns:
        Dict with timestamp, optional error, optional currency, and service response data.

    """
    # Build base attributes with metadata FIRST
    attributes: dict[str, object] = {
        "timestamp": chart_data_last_update,
    }

    # Add error message if service call failed
    if chart_data_error:
        attributes["error"] = chart_data_error

    if currency:
        attributes["currency"] = currency

    if not chart_data_response:
        # No data - only metadata (timestamp, error)
        return attributes

    # Service data goes LAST - after metadata
    if isinstance(chart_data_response, dict):
        if len(chart_data_response) > 1:
            # Multiple keys → wrap to prevent collision with metadata
            attributes["data"] = chart_data_response
        else:
            # Single key → safe to merge directly
            attributes.update(chart_data_response)
    else:
        # If response is array/list/primitive, wrap it in "data" key
        attributes["data"] = chart_data_response

    return attributes
