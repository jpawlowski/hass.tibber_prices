"""Tibber API Client."""

import asyncio
import base64
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, tzinfo
import logging
import math
import socket
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp

from .exceptions import (
    TibberPricesApiClientCommunicationError,
    TibberPricesApiClientError,
    TibberPricesApiClientUnreachableError,
)
from .helpers import flatten_price_info, prepare_headers, verify_graphql_response, verify_response_or_raise
from .queries import TibberPricesQueryType
from .redaction import partial_redact, redact_data

_LOGGER = logging.getLogger(__name__)
_LOGGER_API_DETAILS = logging.getLogger(__name__ + ".details")


def extract_home_timezones(user_data: dict[str, Any]) -> dict[str, str]:
    """
    Extract home_id -> timezone mapping from user_data.

    Args:
        user_data: User data dict from async_get_viewer_details() (required).

    Returns:
        Dict mapping home_id to timezone string (e.g., "Europe/Oslo").

    """
    home_timezones = {}
    viewer = user_data.get("viewer", {})
    homes = viewer.get("homes", [])

    for home in homes:
        home_id = home.get("id")
        timezone = home.get("timeZone")

        if home_id and timezone:
            home_timezones[home_id] = timezone
            _LOGGER_API_DETAILS.debug("Extracted timezone %s for home %s", timezone, partial_redact(home_id))
        elif home_id:
            _LOGGER_API_DETAILS.debug(
                "Home %s has no timezone in user data, will use fallback", partial_redact(home_id)
            )

    return home_timezones


def calculate_day_before_yesterday_midnight(home_timezone: str | None, now: datetime) -> datetime:
    """
    Calculate day before yesterday midnight in home's timezone.

    CRITICAL: `now` must be REAL TIME, NOT TimeService.now().
    This ensures API boundary calculations are based on actual current time,
    not simulated time from TimeService.

    Args:
        home_timezone: Timezone string (e.g., "Europe/Oslo").
                      If None, falls back to the timezone of `now`.
        now: Current time, aware, in the HA system timezone.

    Returns:
        Timezone-aware datetime for day before yesterday midnight.

    """
    now_in_home_tz = now
    if home_timezone:
        try:
            now_in_home_tz = now.astimezone(ZoneInfo(home_timezone))
        except (KeyError, ValueError, OSError) as error:
            _LOGGER.warning(
                "Invalid timezone %s (%s), falling back to HA system timezone",
                home_timezone,
                error,
            )

    # Calculate day before yesterday midnight
    return (now_in_home_tz - timedelta(days=2)).replace(hour=0, minute=0, second=0, microsecond=0)


class TibberPricesApiClient:
    """Tibber API Client."""

    def __init__(
        self,
        access_token: str,
        session: aiohttp.ClientSession,
        user_agent: str,
        now: Callable[[], datetime],
    ) -> None:
        """
        Tibber API Client.

        `now` returns the current real time, aware, in the HA system timezone.
        """
        self._access_token = access_token
        self._session = session
        self._user_agent = user_agent
        self._now = now
        self._request_semaphore = asyncio.Semaphore(2)  # Max 2 concurrent requests

        # Timeout configuration - more granular control
        self._connect_timeout = 10  # Connection timeout in seconds
        self._request_timeout = 25  # Total request timeout in seconds
        self._socket_connect_timeout = 5  # Socket connection timeout

    def day_before_yesterday_midnight(self, home_timezone: str | None) -> datetime:
        """Return where the recent-price window starts for a home, by the client's clock."""
        return calculate_day_before_yesterday_midnight(home_timezone, self._now())

    async def async_get_viewer_details(self) -> Any:
        """Get comprehensive viewer and home details from Tibber API."""
        return await self._api_wrapper(
            data={
                "query": """
                    {
                        viewer {
                            userId
                            name
                            login
                            accountType
                            homes {
                                id
                                type
                                appNickname
                                appAvatar
                                size
                                timeZone
                                mainFuseSize
                                numberOfResidents
                                primaryHeatingSource
                                hasVentilationSystem
                                address {
                                    address1
                                    address2
                                    address3
                                    postalCode
                                    city
                                    country
                                    latitude
                                    longitude
                                }
                                owner {
                                    id
                                    firstName
                                    lastName
                                    isCompany
                                    name
                                    contactInfo {
                                        email
                                        mobile
                                    }
                                    language
                                }
                                meteringPointData {
                                    consumptionEan
                                    gridCompany
                                    gridAreaCode
                                    priceAreaCode
                                    productionEan
                                    energyTaxType
                                    vatType
                                    estimatedAnnualConsumption
                                }
                                currentSubscription {
                                    id
                                    status
                                    validFrom
                                    validTo
                                    priceInfo {
                                        current {
                                            currency
                                        }
                                    }
                                }
                                features {
                                    realTimeConsumptionEnabled
                                }
                            }
                        }
                    }
                """
            },
            query_type=TibberPricesQueryType.USER,
        )

    async def async_get_price_info(self, home_id: str, user_data: dict[str, Any]) -> dict:
        """
        Get price info for a single home.

        Uses timezone-aware cursor calculation based on the home's actual timezone
        from Tibber API (not HA system timezone). This ensures correct "day before yesterday
        midnight" calculation for homes in different timezones.

        Args:
            home_id: Home ID to fetch price data for.
            user_data: User data dict containing home metadata (including timezone).
                      REQUIRED - must be fetched before calling this method.

        Returns:
            Dict with "home_id", "price_info", and other home data.

        Raises:
            TibberPricesApiClientError: If user_data or home_id is missing, or the request fails.

        """
        if not user_data:
            msg = "User data required for timezone-aware price fetching - fetch user data first"
            raise TibberPricesApiClientError(msg)

        if not home_id:
            msg = "Home ID is required"
            raise TibberPricesApiClientError(msg)

        # Build home_id -> timezone mapping from user_data
        home_timezones = extract_home_timezones(user_data)

        # Get timezone for this home (fallback to HA system timezone)
        home_tz = home_timezones.get(home_id)

        # Calculate cursor: day before yesterday midnight in home's timezone
        start = self.day_before_yesterday_midnight(home_tz)
        cursor = self._encode_cursor(start)

        # The two days up to today's midnight: 192 intervals, or four more or less around a clock change
        interval_count = self._calculate_interval_count(start, start + timedelta(days=2), start.tzinfo)

        # Simple single-home query (no alias needed)
        query = f"""
            {{viewer{{
                home(id: "{home_id}") {{
                    id
                    currentSubscription {{
                        priceInfoRange(resolution:QUARTER_HOURLY, first:{interval_count}, after: "{cursor}") {{
                            pageInfo{{ count }}
                            edges{{node{{
                                startsAt total energy tax level
                            }}}}
                        }}
                        priceInfo(resolution:QUARTER_HOURLY) {{
                            today{{startsAt total energy tax level}}
                            tomorrow{{startsAt total energy tax level}}
                        }}
                    }}
                }}
            }}}}
        """

        _LOGGER.debug("Fetching price info for home %s", partial_redact(home_id))

        data = await self._api_wrapper(
            data={"query": query},
            query_type=TibberPricesQueryType.PRICE_INFO,
        )

        # Parse response
        viewer = data.get("viewer", {})
        home = viewer.get("home")

        if not home:
            _LOGGER.warning("Home %s not found in API response", partial_redact(home_id))
            return {"home_id": home_id, "price_info": []}

        if "currentSubscription" in home and home["currentSubscription"] is not None:
            price_info = flatten_price_info(home["currentSubscription"])
        else:
            _LOGGER.warning(
                "Home %s has no active subscription - price data will be unavailable",
                partial_redact(home_id),
            )
            price_info = []

        return {
            "home_id": home_id,
            "price_info": price_info,
        }

    async def async_get_price_info_range(
        self,
        home_id: str,
        user_data: dict[str, Any],
        start_time: datetime,
        end_time: datetime,
    ) -> dict:
        """
        Get historical price info for a specific time range using priceInfoRange endpoint.

        Uses the priceInfoRange GraphQL endpoint for flexible historical data queries.
        Intended for intervals BEFORE "day before yesterday midnight" (outside PRICE_INFO scope).

        Automatically handles API pagination if Tibber limits batch size.

        Args:
            home_id: Home ID to fetch price data for.
            user_data: User data dict containing home metadata (including timezone).
            start_time: Start of the range (inclusive, timezone-aware).
            end_time: End of the range (exclusive, timezone-aware).

        Returns:
            Dict with "home_id" and "price_info" (list of intervals).

        Raises:
            TibberPricesApiClientError: If arguments invalid or request fails.

        """
        if not user_data:
            msg = "User data required for timezone-aware price fetching - fetch user data first"
            raise TibberPricesApiClientError(msg)

        if not home_id:
            msg = "Home ID is required"
            raise TibberPricesApiClientError(msg)

        # In UTC: times in one zone compare by wall clock, which runs twice through the repeated hour
        if start_time.astimezone(UTC) >= end_time.astimezone(UTC):
            msg = f"Invalid time range: start_time ({start_time}) must be before end_time ({end_time})"
            raise TibberPricesApiClientError(msg)

        _LOGGER_API_DETAILS.debug(
            "fetch_price_info_range called with: start_time=%s (type=%s, tzinfo=%s), end_time=%s (type=%s, tzinfo=%s)",
            start_time,
            type(start_time),
            start_time.tzinfo,
            end_time,
            type(end_time),
            end_time.tzinfo,
        )

        # Calculate cursor and interval count
        start_cursor = self._encode_cursor(start_time)
        home_timezone = extract_home_timezones(user_data).get(home_id)
        interval_count = self._calculate_interval_count(
            start_time, end_time, ZoneInfo(home_timezone) if home_timezone else start_time.tzinfo
        )

        _LOGGER_API_DETAILS.debug(
            "Calculated cursor for range: start_time=%s, cursor_time=%s, encoded=%s",
            start_time,
            start_time,
            start_cursor,
        )

        # Fetch all intervals with automatic paging
        price_info = await self._fetch_price_info_with_paging(
            home_id=home_id,
            start_cursor=start_cursor,
            interval_count=interval_count,
        )

        return {
            "home_id": home_id,
            "price_info": price_info,
        }

    def _calculate_interval_count(self, start_time: datetime, end_time: datetime, home_tz: tzinfo | None) -> int:
        """
        Return how many intervals start in a range: hourly before 2025-10-01 in the home's time, quarter-hourly since.

        Rounds up, so a bound off the interval grid asks for one interval too many rather than one too few.
        """
        start, end = start_time.astimezone(UTC), end_time.astimezone(UTC)
        resolution_change = min(max(datetime(2025, 10, 1, tzinfo=home_tz).astimezone(UTC), start), end)
        hourly = math.ceil((resolution_change - start) / timedelta(hours=1))
        quarter_hourly = math.ceil((end - resolution_change) / timedelta(minutes=15))
        _LOGGER_API_DETAILS.debug("Expecting %d hourly and %d quarter-hourly intervals", hourly, quarter_hourly)
        return hourly + quarter_hourly

    async def _fetch_price_info_with_paging(
        self,
        home_id: str,
        start_cursor: str,
        interval_count: int,
    ) -> list[dict[str, Any]]:
        """
        Fetch price info with automatic pagination if API limits batch size.

        GraphQL Cursor Pagination:
        - endCursor points to the last returned element (inclusive)
        - Use 'after: endCursor' to get elements AFTER that cursor
        - If count < requested, more pages available

        Args:
            home_id: Home ID to fetch price data for.
            start_cursor: Base64-encoded start cursor.
            interval_count: Total number of intervals to fetch.

        Returns:
            List of all price interval dicts across all pages.

        """
        price_info = []
        remaining_intervals = interval_count
        cursor = start_cursor
        page = 0

        while remaining_intervals > 0:
            page += 1

            # Fetch one page
            page_data = await self._fetch_single_page(
                home_id=home_id,
                cursor=cursor,
                requested_count=remaining_intervals,
                page=page,
            )

            if not page_data:
                break

            # Extract intervals and pagination info
            page_intervals = page_data["intervals"]
            returned_count = page_data["count"]
            end_cursor = page_data["end_cursor"]
            has_next_page = page_data.get("has_next_page", False)

            price_info.extend(page_intervals)

            _LOGGER_API_DETAILS.debug(
                "Page %d: Received %d intervals for home %s (total so far: %d/%d, endCursor=%s, hasNextPage=%s)",
                page,
                returned_count,
                partial_redact(home_id),
                len(price_info),
                interval_count,
                end_cursor,
                has_next_page,
            )

            # Update remaining count
            remaining_intervals -= returned_count

            # Check if we need more pages
            # Continue if: (1) we still need more intervals AND (2) API has more data
            if remaining_intervals > 0 and end_cursor:
                cursor = end_cursor
                _LOGGER_API_DETAILS.debug(
                    "Still need %d more intervals - fetching next page with cursor %s",
                    remaining_intervals,
                    cursor,
                )
            else:
                # Done: Either we have all intervals we need, or API has no more data
                if remaining_intervals > 0:
                    _LOGGER.warning(
                        "API has no more data - received %d out of %d requested intervals (missing %d)",
                        len(price_info),
                        interval_count,
                        remaining_intervals,
                    )
                else:
                    _LOGGER.debug(
                        "Pagination complete - received all %d requested intervals",
                        interval_count,
                    )
                break

        _LOGGER_API_DETAILS.debug(
            "Fetched %d total historical intervals for home %s across %d page(s)",
            len(price_info),
            partial_redact(home_id),
            page,
        )

        return price_info

    async def _fetch_single_page(
        self,
        home_id: str,
        cursor: str,
        requested_count: int,
        page: int,
    ) -> dict[str, Any] | None:
        """
        Fetch a single page of price intervals.

        Args:
            home_id: Home ID to fetch price data for.
            cursor: Base64-encoded cursor for this page.
            requested_count: Number of intervals to request.
            page: Page number (for logging).

        Returns:
            Dict with "intervals", "count", and "end_cursor" keys, or None if no data.

        """
        query = f"""
            {{viewer{{
                home(id: "{home_id}") {{
                    id
                    currentSubscription {{
                        priceInfoRange(resolution:QUARTER_HOURLY, first:{requested_count}, after: "{cursor}") {{
                            pageInfo{{
                                count
                                hasNextPage
                                startCursor
                                endCursor
                            }}
                            edges{{
                                cursor
                                node{{
                                    startsAt total energy tax level
                                }}
                            }}
                        }}
                    }}
                }}
            }}}}
        """

        _LOGGER_API_DETAILS.debug(
            "Fetching historical price info for home %s (page %d): %d intervals from cursor %s",
            partial_redact(home_id),
            page,
            requested_count,
            cursor,
        )

        data = await self._api_wrapper(
            data={"query": query},
            query_type=TibberPricesQueryType.PRICE_INFO_RANGE,
        )

        # Parse response
        viewer = data.get("viewer", {})
        home = viewer.get("home")

        if not home:
            _LOGGER.warning("Home %s not found in API response", partial_redact(home_id))
            return None

        if "currentSubscription" not in home or home["currentSubscription"] is None:
            _LOGGER.warning(
                "Home %s has no active subscription - price data will be unavailable", partial_redact(home_id)
            )
            return None

        # Extract priceInfoRange data
        subscription = home["currentSubscription"]
        price_info_range = subscription.get("priceInfoRange", {})
        page_info = price_info_range.get("pageInfo", {})
        edges = price_info_range.get("edges", [])

        # Flatten edges to interval list
        intervals = [edge["node"] for edge in edges if "node" in edge]

        return {
            "intervals": intervals,
            "count": page_info.get("count", len(intervals)),
            "end_cursor": page_info.get("endCursor"),
            "has_next_page": page_info.get("hasNextPage", False),
        }

    def _encode_cursor(self, timestamp: datetime) -> str:
        """
        Encode a timestamp as base64 cursor for GraphQL API.

        Args:
            timestamp: Timezone-aware datetime to encode.

        Returns:
            Base64-encoded ISO timestamp string.

        """
        iso_string = timestamp.isoformat()
        return base64.b64encode(iso_string.encode()).decode()

    async def _make_request(
        self,
        headers: dict[str, str],
        data: dict,
        query_type: TibberPricesQueryType,
    ) -> dict[str, Any]:
        """Make an API request with comprehensive error handling for network issues."""
        _LOGGER_API_DETAILS.debug("Making API request for query type %s", query_type.value)

        try:
            # More granular timeout configuration for better network failure handling
            timeout = aiohttp.ClientTimeout(
                total=self._request_timeout,  # Total request timeout: 25s
                connect=self._connect_timeout,  # Connection timeout: 10s
                sock_connect=self._socket_connect_timeout,  # Socket connection: 5s
            )

            response = await self._session.request(
                method="POST",
                url="https://api.tibber.com/v1-beta/gql",
                headers=headers,
                json=data,
                timeout=timeout,
            )

            verify_response_or_raise(response)
            response_json = await response.json()
            if _LOGGER_API_DETAILS.isEnabledFor(logging.DEBUG):
                _LOGGER_API_DETAILS.debug("Received API response: %s", redact_data(response_json))

            await verify_graphql_response(response_json, query_type)

            return response_json["data"]

        except TimeoutError as error:
            raise TibberPricesApiClientUnreachableError(
                TibberPricesApiClientCommunicationError.TIMEOUT_ERROR.format(exception=str(error))
            ) from error

        except (aiohttp.ClientResponseError, aiohttp.ClientSSLError) as error:
            raise TibberPricesApiClientCommunicationError(
                TibberPricesApiClientCommunicationError.CONNECTION_ERROR.format(exception=str(error))
            ) from error

        except aiohttp.ClientError as error:
            raise TibberPricesApiClientUnreachableError(
                TibberPricesApiClientCommunicationError.CONNECTION_ERROR.format(exception=str(error))
            ) from error

        except socket.gaierror as error:
            raise TibberPricesApiClientUnreachableError(
                TibberPricesApiClientCommunicationError.CONNECTION_ERROR.format(
                    exception=self._describe_dns_error(error)
                )
            ) from error

        except OSError as error:
            raise TibberPricesApiClientUnreachableError(
                TibberPricesApiClientCommunicationError.CONNECTION_ERROR.format(
                    exception=self._describe_network_error(error)
                )
            ) from error

    @staticmethod
    def _describe_dns_error(error: socket.gaierror) -> str:
        """Describe DNS resolution errors with IPv4/IPv6 dual stack considerations."""
        error_msg = str(error)

        if "Name or service not known" in error_msg:
            return "DNS resolution failed - domain name not found"
        if "Temporary failure in name resolution" in error_msg:
            return "DNS resolution temporarily failed - network or DNS server issue"
        if "Address family for hostname not supported" in error_msg:
            return "DNS resolution failed - IPv4/IPv6 address family not supported"
        if "No address associated with hostname" in error_msg:
            return "DNS resolution failed - no IPv4/IPv6 addresses found"
        return f"DNS resolution failed - check internet connection: {error_msg}"

    @staticmethod
    def _describe_network_error(error: OSError) -> str:
        """Describe network-level errors with IPv4/IPv6 dual stack considerations."""
        error_msg = str(error)
        errno = getattr(error, "errno", None)

        # Common IPv4/IPv6 dual stack network error codes
        errno_network_unreachable = 101  # ENETUNREACH
        errno_host_unreachable = 113  # EHOSTUNREACH
        errno_connection_refused = 111  # ECONNREFUSED
        errno_connection_timeout = 110  # ETIMEDOUT

        if errno == errno_network_unreachable:
            return "Network unreachable - check internet connection or IPv4/IPv6 routing"
        if errno == errno_host_unreachable:
            return "Host unreachable - routing issue or IPv4/IPv6 connectivity problem"
        if errno == errno_connection_refused:
            return "Connection refused - server not accepting connections"
        if errno == errno_connection_timeout:
            return "Connection timed out - network latency or server overload"
        if "Address family not supported" in error_msg:
            return "Address family not supported - IPv4/IPv6 configuration issue"
        if "Protocol not available" in error_msg:
            return "Protocol not available - IPv4/IPv6 stack configuration issue"
        if "Network is down" in error_msg:
            return "Network interface is down - check network adapter"
        if "Permission denied" in error_msg:
            return "Network permission denied - firewall or security restriction"
        return f"Network error - internet may be down: {error_msg}"

    async def _api_wrapper(
        self,
        data: dict | None = None,
        headers: dict | None = None,
        query_type: TibberPricesQueryType = TibberPricesQueryType.USER,
    ) -> Any:
        """
        Send one request to the API and return its data.

        Nothing is retried here: the first failure is raised, mapped to the
        exception hierarchy in ``exceptions.py``, and the coordinator tries again
        on its next update.
        """
        headers = headers or prepare_headers(self._access_token, self._user_agent)
        async with self._request_semaphore:
            return await self._make_request(headers, data or {}, query_type)
