"""
User data refresh service handler.

This module implements the `refresh_user_data` service, which forces a refresh
of user profile and home information from the Tibber API.

Features:
- Force refresh of cached user data
- Bypass 24h cache TTL
- Return updated user profile and homes
- Error handling for API failures

Service: tibber_prices.refresh_user_data
Response: JSON with refresh status and updated data

"""

from typing import TYPE_CHECKING, Any, Final

import probatio

from custom_components.tibber_prices.api import TibberPricesApiClientAuthenticationError
from custom_components.tibber_prices.const import DOMAIN
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .helpers import get_entry_and_data

if TYPE_CHECKING:
    from homeassistant.core import ServiceCall

# Service constants
REFRESH_USER_DATA_SERVICE_NAME: Final = "refresh_user_data"
ATTR_ENTRY_ID: Final = "entry_id"

# Service schema
REFRESH_USER_DATA_SERVICE_SCHEMA: Final = probatio.Schema(
    {
        probatio.Optional(ATTR_ENTRY_ID, default=""): str,
    }
)


async def handle_refresh_user_data(call: ServiceCall) -> dict[str, Any]:
    """
    Refresh user data for a specific config entry.

    Forces a refresh of user profile and home information from Tibber API,
    bypassing the 24-hour cache TTL. Returns updated information or error details.

    See services.yaml for detailed parameter documentation.

    Args:
        call: Service call with parameters

    Returns:
        Dictionary with refresh status and updated data

    Raises:
        HomeAssistantError: If Tibber rejected the access token; a reauth flow is started

    """
    entry_id = call.data.get(ATTR_ENTRY_ID, "")
    hass = call.hass

    # Get the entry and coordinator
    try:
        entry, coordinator, _ = get_entry_and_data(hass, entry_id)
    except ServiceValidationError as ex:
        return {
            "success": False,
            "message": f"Invalid entry ID: {ex}",
        }

    # Force refresh user data using the public method
    try:
        updated = await coordinator.refresh_user_data()
    except TibberPricesApiClientAuthenticationError as ex:
        entry.async_start_reauth(hass)
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="invalid_access_token") from ex
    else:
        if updated:
            user_profile = coordinator.get_user_profile()
            homes = coordinator.get_user_homes()

            return {
                "success": True,
                "message": "User data refreshed successfully",
                "user_profile": user_profile,
                "homes_count": len(homes),
                "homes": homes,
                "last_updated": user_profile.get("last_updated"),
            }
        return {
            "success": False,
            "message": "User data was already up to date",
        }
