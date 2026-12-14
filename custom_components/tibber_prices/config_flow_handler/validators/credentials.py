"""API token check against Tibber and the errors it raises."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

from custom_components.tibber_prices.api import (
    TibberPricesApiClient,
    TibberPricesApiClientAuthenticationError,
    TibberPricesApiClientError,
    TibberPricesApiClientRateLimitError,
    TibberPricesApiClientUnreachableError,
)
from custom_components.tibber_prices.const import DOMAIN
from custom_components.tibber_prices.utils.user_agent import build_user_agent
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util


class TibberPricesInvalidAuthError(HomeAssistantError):
    """Error to indicate invalid authentication."""


class TibberPricesCannotConnectError(HomeAssistantError):
    """Error to indicate that Tibber did not answer at all."""


class TibberPricesServiceError(HomeAssistantError):
    """Error to indicate that Tibber answered the token check with an error."""


class TibberPricesRateLimitedError(HomeAssistantError):
    """Error to indicate that Tibber rate-limited the token check."""


async def validate_api_token(hass: HomeAssistant, token: str) -> dict:
    """
    Validate Tibber API token.

    Args:
        hass: Home Assistant instance
        token: Tibber API access token

    Returns:
        dict with viewer data on success

    Raises:
        TibberPricesInvalidAuthError: Invalid token
        TibberPricesRateLimitedError: Tibber rate-limited the request
        TibberPricesCannotConnectError: Tibber did not answer
        TibberPricesServiceError: Tibber answered with an error

    """
    try:
        integration = await async_get_integration(hass, DOMAIN)
        client = TibberPricesApiClient(
            access_token=token,
            session=async_create_clientsession(hass),
            user_agent=build_user_agent(integration),
            now=dt_util.now,
        )
        result = await client.async_get_viewer_details()
        return result["viewer"]
    except TibberPricesApiClientAuthenticationError as exception:
        raise TibberPricesInvalidAuthError from exception
    except TibberPricesApiClientRateLimitError as exception:
        raise TibberPricesRateLimitedError from exception
    except TibberPricesApiClientUnreachableError as exception:
        raise TibberPricesCannotConnectError from exception
    except TibberPricesApiClientError as exception:
        raise TibberPricesServiceError(str(exception)) from exception
