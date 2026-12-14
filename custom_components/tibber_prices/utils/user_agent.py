"""The User-Agent the integration identifies itself with to Tibber."""

from typing import TYPE_CHECKING

from homeassistant.const import __version__ as HA_VERSION

if TYPE_CHECKING:
    from homeassistant.loader import Integration


def build_user_agent(integration: Integration) -> str:
    """Name Home Assistant and this integration with their versions."""
    version = str(integration.version) if integration.version else "unknown"
    return f"HomeAssistant/{HA_VERSION} tibber_prices/{version}"
