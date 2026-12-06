"""Helper functions for API response processing."""

import logging
from typing import TYPE_CHECKING

from homeassistant.const import __version__ as ha_version

if TYPE_CHECKING:
    import aiohttp

    from .queries import TibberPricesQueryType

from .exceptions import (
    TibberPricesApiClientAuthenticationError,
    TibberPricesApiClientPermissionError,
    TibberPricesApiClientRateLimitError,
    TibberPricesApiClientTransientError,
)

_LOGGER = logging.getLogger(__name__)
_LOGGER_DETAILS = logging.getLogger(__name__ + ".details")

HTTP_BAD_REQUEST = 400
HTTP_UNAUTHORIZED = 401
HTTP_FORBIDDEN = 403
HTTP_TOO_MANY_REQUESTS = 429


def parse_retry_after(value: object) -> int | None:
    """Return the seconds a Retry-After value asks to wait, or None when it is missing or not a number."""
    if value is None or isinstance(value, bool):
        return None
    try:
        seconds = int(float(str(value).strip()))
    except OverflowError, ValueError:
        return None
    return max(seconds, 0)


def verify_response_or_raise(response: aiohttp.ClientResponse) -> None:
    """
    Verify HTTP response and map to appropriate exceptions.

    Error Mapping:
    - 401 Unauthorized → AuthenticationError (the coordinator starts reauth)
    - 403 Forbidden → PermissionError (the coordinator retries on its next update)
    - 429 Too Many Requests → RateLimitError with the Retry-After seconds
    - 400 Bad Request → TransientError (invalid query)
    - Other errors → aiohttp.ClientResponseError, mapped to CommunicationError by the client
    """
    if response.status == HTTP_UNAUTHORIZED:
        raise TibberPricesApiClientAuthenticationError(TibberPricesApiClientAuthenticationError.INVALID_CREDENTIALS)

    if response.status == HTTP_FORBIDDEN:
        raise TibberPricesApiClientPermissionError(TibberPricesApiClientPermissionError.INSUFFICIENT_PERMISSIONS)

    if response.status == HTTP_TOO_MANY_REQUESTS:
        raise TibberPricesApiClientRateLimitError(parse_retry_after(response.headers.get("Retry-After")))

    if response.status == HTTP_BAD_REQUEST:
        raise TibberPricesApiClientTransientError(
            TibberPricesApiClientTransientError.INVALID_QUERY_ERROR.format(
                message="Bad request - likely invalid GraphQL query"
            )
        )

    response.raise_for_status()


async def verify_graphql_response(response_json: dict, query_type: TibberPricesQueryType) -> None:
    """
    Verify GraphQL response and map error codes to appropriate exceptions.

    GraphQL Error Code Mapping:
    - UNAUTHENTICATED → AuthenticationError (the coordinator starts reauth)
    - FORBIDDEN → PermissionError (the coordinator retries on its next update)
    - RATE_LIMITED/TOO_MANY_REQUESTS → RateLimitError with extensions.retryAfter
    - VALIDATION_ERROR/GRAPHQL_VALIDATION_FAILED → TransientError (invalid query)
    - Other codes → TransientError (with the message)
    - Empty data → TransientError (API has no data)
    """
    if "errors" in response_json:
        errors = response_json["errors"]
        if not errors:
            raise TibberPricesApiClientTransientError(TibberPricesApiClientTransientError.UNKNOWN_ERROR)

        error = errors[0]
        if not isinstance(error, dict):
            raise TibberPricesApiClientTransientError(
                TibberPricesApiClientTransientError.MALFORMED_ERROR.format(error=error)
            )

        message = error.get("message", "Unknown error")
        extensions = error.get("extensions") or {}
        error_code = extensions.get("code")

        if error_code == "UNAUTHENTICATED":
            raise TibberPricesApiClientAuthenticationError(TibberPricesApiClientAuthenticationError.INVALID_CREDENTIALS)
        if error_code == "FORBIDDEN":
            raise TibberPricesApiClientPermissionError(TibberPricesApiClientPermissionError.INSUFFICIENT_PERMISSIONS)
        if error_code in ("RATE_LIMITED", "TOO_MANY_REQUESTS"):
            raise TibberPricesApiClientRateLimitError(parse_retry_after(extensions.get("retryAfter")))
        if error_code in ("VALIDATION_ERROR", "GRAPHQL_VALIDATION_FAILED"):
            raise TibberPricesApiClientTransientError(
                TibberPricesApiClientTransientError.INVALID_QUERY_ERROR.format(message=message)
            )

        _LOGGER_DETAILS.debug("Tibber API GraphQL error code: %s", error_code or "unknown")
        raise TibberPricesApiClientTransientError(
            TibberPricesApiClientTransientError.GRAPHQL_ERROR.format(message=message)
        )

    if "data" not in response_json or response_json["data"] is None:
        raise TibberPricesApiClientTransientError(
            TibberPricesApiClientTransientError.GRAPHQL_ERROR.format(message="Response missing data object")
        )

    if is_data_empty(response_json["data"], query_type.value):
        _LOGGER_DETAILS.debug("Empty data detected for query_type: %s - API has no data available", query_type)
        raise TibberPricesApiClientTransientError(
            TibberPricesApiClientTransientError.EMPTY_DATA_ERROR.format(query_type=query_type.value)
        )


def _check_user_data_empty(data: dict) -> bool:
    """Check if user data is empty or incomplete."""
    has_user_id = (
        "viewer" in data
        and isinstance(data["viewer"], dict)
        and "userId" in data["viewer"]
        and data["viewer"]["userId"] is not None
    )
    has_homes = (
        "viewer" in data
        and isinstance(data["viewer"], dict)
        and "homes" in data["viewer"]
        and isinstance(data["viewer"]["homes"], list)
        and len(data["viewer"]["homes"]) > 0
    )
    is_empty = not has_user_id or not has_homes
    _LOGGER_DETAILS.debug(
        "Viewer check - has_user_id: %s, has_homes: %s, is_empty: %s",
        has_user_id,
        has_homes,
        is_empty,
    )
    return is_empty


def _check_price_info_empty(data: dict) -> bool:
    """
    Check if price_info data is empty or incomplete.

    Note: Missing currentSubscription is VALID (home without active contract).
    Only check for structural issues, not missing data that legitimately might not exist.
    """
    viewer = data.get("viewer", {})
    home_data = viewer.get("home")

    if not home_data:
        _LOGGER_DETAILS.debug("No home data found in price_info response")
        return True

    _LOGGER_DETAILS.debug("Checking price_info for single home")

    # Missing currentSubscription is VALID - home has no active contract
    # This is not an "empty data" error, it's a legitimate state
    if "currentSubscription" not in home_data or home_data["currentSubscription"] is None:
        _LOGGER_DETAILS.debug("No currentSubscription - home has no active contract (valid state)")
        return False  # NOT empty - this is expected for homes without subscription

    subscription = home_data["currentSubscription"]

    # Check priceInfoRange (yesterday data - optional, may not be available)
    has_yesterday = (
        "priceInfoRange" in subscription
        and subscription["priceInfoRange"] is not None
        and "edges" in subscription["priceInfoRange"]
        and subscription["priceInfoRange"]["edges"]
    )

    # Check priceInfo for today's data (required if subscription exists)
    has_price_info = "priceInfo" in subscription and subscription["priceInfo"] is not None
    has_today = (
        has_price_info
        and "today" in subscription["priceInfo"]
        and subscription["priceInfo"]["today"] is not None
        and len(subscription["priceInfo"]["today"]) > 0
    )

    # Consider the response valid if EITHER today's intervals OR the priceInfoRange
    # edges are present. Some markets/accounts (e.g. NL hourly accounts) return an
    # empty priceInfo(QUARTER_HOURLY).today while priceInfoRange still delivers the
    # full set of intervals. Requiring today's data alone would wrongly classify
    # such a complete response as "empty" and block setup. priceInfoRange is the
    # authoritative source the interval pool uses, so its presence means we have data.
    is_empty = not has_today and not has_yesterday

    _LOGGER_DETAILS.debug(
        "Price info check - priceInfoRange: %s, today: %s, is_empty: %s",
        bool(has_yesterday),
        bool(has_today),
        is_empty,
    )
    return is_empty


def _check_price_info_range_empty(data: dict) -> bool:
    """
    Check if price_info_range data is empty or incomplete.

    For historical range queries, empty edges array is VALID (no data available
    for that time range, e.g., too old). Only structural problems are errors.
    """
    viewer = data.get("viewer", {})
    home_data = viewer.get("home")

    if not home_data:
        _LOGGER_DETAILS.debug("No home data found in price_info_range response")
        return True

    subscription = home_data.get("currentSubscription")
    if not subscription:
        _LOGGER_DETAILS.debug("Missing currentSubscription in home")
        return True

    # For price_info_range, check if the structure exists
    # Empty edges array is VALID (no data for that time range)
    price_info_range = subscription.get("priceInfoRange")
    if price_info_range is None:
        _LOGGER_DETAILS.debug("Missing priceInfoRange in subscription")
        return True

    if "edges" not in price_info_range:
        _LOGGER_DETAILS.debug("Missing edges key in priceInfoRange")
        return True

    edges = price_info_range["edges"]
    if not isinstance(edges, list):
        _LOGGER_DETAILS.debug("priceInfoRange edges is not a list")
        return True

    # Empty edges is VALID for historical queries (data not available)
    _LOGGER_DETAILS.debug(
        "Price info range check - structure valid, edge_count: %s (empty is OK for old data)",
        len(edges),
    )
    return False  # Structure is valid, even if edges is empty


def is_data_empty(data: dict, query_type: str) -> bool:
    """
    Check if the response data is empty or incomplete.

    For viewer data:
    - Must have userId and homes
    - If either is missing, data is considered empty
    - If homes is empty, data is considered empty
    - If userId is None, data is considered empty

    For price info:
    - Must have range data
    - Must have today data
    - tomorrow can be empty if we have valid historical and today data

    For price info range:
    - Must have priceInfoRange with edges
    Used by interval pool for historical data fetching
    """
    _LOGGER_DETAILS.debug("Checking if data is empty for query_type %s", query_type)

    try:
        if query_type == "user":
            return _check_user_data_empty(data)
        if query_type == "price_info":
            return _check_price_info_empty(data)
        if query_type == "price_info_range":
            return _check_price_info_range_empty(data)

        # Unknown query type
        _LOGGER_DETAILS.debug("Unknown query type %s, treating as non-empty", query_type)
    except (KeyError, IndexError, TypeError) as error:
        _LOGGER_DETAILS.debug("Error checking data emptiness: %s", error)
        return True
    else:
        return False


def prepare_headers(access_token: str, version: str) -> dict[str, str]:
    """Prepare headers for API request."""
    return {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
        "User-Agent": f"HomeAssistant/{ha_version} tibber_prices/{version}",
    }


def flatten_price_info(subscription: dict) -> list[dict]:
    """
    Transform and flatten priceInfo from full API data structure.

    Returns a flat list of all price intervals ordered as:
    [day_before_yesterday_prices, yesterday_prices, today_prices, tomorrow_prices]

    priceInfoRange fetches 192 quarter-hourly intervals starting from the day before
    yesterday midnight (2 days of historical data), which provides sufficient data
    for calculating trailing 24h averages for all intervals including yesterday.

    Args:
        subscription: The currentSubscription dictionary from API response.

    Returns:
        A flat list containing all price dictionaries (startsAt, total, level).

    """
    # Use 'or {}' to handle None values (API may return None during maintenance)
    price_info_range = subscription.get("priceInfoRange") or {}

    # Transform priceInfoRange edges data (extract historical quarter-hourly prices)
    # This contains 192 intervals (2 days) starting from day before yesterday midnight
    historical_prices = []
    if "edges" in price_info_range:
        edges = price_info_range["edges"]

        for edge in edges:
            if "node" not in edge:
                _LOGGER.debug("Skipping edge without node: %s", edge)
                continue
            historical_prices.append(edge["node"])

    # Return all intervals as a single flattened array
    # Use 'or {}' to handle None values (API may return None during maintenance)
    price_info = subscription.get("priceInfo") or {}
    return historical_prices + (price_info.get("today") or []) + (price_info.get("tomorrow") or [])
