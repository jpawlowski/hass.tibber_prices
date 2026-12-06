"""
Chart data export service handler.

This module implements the `get_chartdata` service, which exports price data in various
formats for chart visualization (ApexCharts, custom dashboards, external integrations).
The response itself is built in utils/chart_data.py, which the chart sensors share.

Service: tibber_prices.get_chartdata
Response: JSON with chart-ready data

"""

from typing import TYPE_CHECKING, Any, Final

from custom_components.tibber_prices.utils.chart_data import (
    ATTR_ENTRY_ID,
    ATTR_VIEW,
    CHARTDATA_SERVICE_SCHEMA,
    build_chartdata_response,
)
from custom_components.tibber_prices.utils.entity_resolver import resolve_entity_references

from .helpers import resolve_service_target

if TYPE_CHECKING:
    from homeassistant.core import ServiceCall

__all__ = ["CHARTDATA_SERVICE_NAME", "CHARTDATA_SERVICE_SCHEMA", "handle_chartdata"]

CHARTDATA_SERVICE_NAME: Final = "get_chartdata"

# Parameter types for entity reference resolution
_CHARTDATA_ENTITY_PARAMS: dict[str, type] = {
    "round_decimals": int,
}


async def handle_chartdata(call: ServiceCall) -> dict[str, Any]:
    """Return price data in chart-friendly format for a get_chartdata call."""
    data, resolved_refs = resolve_entity_references(call.hass, call.data, _CHARTDATA_ENTITY_PARAMS)
    target = resolve_service_target(call.hass, data.get(ATTR_ENTRY_ID, ""), data.get(ATTR_VIEW, ""))
    return build_chartdata_response(target.coordinator, data, resolved_refs)
