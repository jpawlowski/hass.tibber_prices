"""Test how the API client maps Tibber's failures and how the coordinator retries them."""

from datetime import timedelta
import logging
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

import aiohttp
import pytest

from custom_components.tibber_prices.api import (
    TibberPricesApiClient,
    TibberPricesApiClientCommunicationError,
    TibberPricesApiClientPermissionError,
    TibberPricesApiClientRateLimitError,
    TibberPricesApiClientUnreachableError,
)
from custom_components.tibber_prices.api.helpers import parse_retry_after
from custom_components.tibber_prices.coordinator.constants import RATE_LIMIT_MIN_RETRY_AFTER, UPDATE_INTERVAL
from custom_components.tibber_prices.coordinator.core import TibberPricesDataUpdateCoordinator
from custom_components.tibber_prices.coordinator.price_data_manager import TibberPricesPriceDataManager
from custom_components.tibber_prices.utils.log_adapter import TibberPricesLogAdapter
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.util import dt as dt_util

_LOG = TibberPricesLogAdapter(logging.getLogger(__name__), "[Test]")


def _response(status: int = 200, headers: dict[str, str] | None = None, body: Any = None) -> Mock:
    response = Mock()
    response.status = status
    response.headers = headers or {}
    response.json = AsyncMock(return_value=body)
    response.raise_for_status = Mock()
    return response


def _server_error() -> Mock:
    response = _response(status=500)
    response.raise_for_status.side_effect = aiohttp.ClientResponseError(Mock(), (), status=500)
    return response


def _client(*responses: Any) -> tuple[TibberPricesApiClient, AsyncMock]:
    session = Mock()
    session.request = AsyncMock(side_effect=list(responses))
    return TibberPricesApiClient(
        access_token="token", session=session, version="1.0.0", ha_version="2026.12.0", now=dt_util.now
    ), session.request


def _manager() -> TibberPricesPriceDataManager:
    return TibberPricesPriceDataManager(
        api=Mock(),
        store=Mock(),
        log=_LOG,
        user_update_interval=timedelta(days=1),
        time=Mock(),
        home_id="home-123",
        interval_pool=Mock(),
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    ("header", "expected"),
    [
        pytest.param({"Retry-After": "42"}, 42, id="seconds"),
        pytest.param({}, None, id="missing"),
        pytest.param({"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"}, None, id="http-date"),
    ],
)
async def test_http_429_raises_rate_limit_error(header: dict[str, str], expected: int | None) -> None:
    """An HTTP 429 becomes a rate-limit error carrying the Retry-After seconds."""
    client, request = _client(_response(status=429, headers=header))

    with pytest.raises(TibberPricesApiClientRateLimitError) as raised:
        await client.async_get_viewer_details()

    assert raised.value.retry_after == expected
    assert isinstance(raised.value, TibberPricesApiClientCommunicationError)
    request.assert_awaited_once()


@pytest.mark.unit
@pytest.mark.parametrize(
    ("extensions", "expected"),
    [
        pytest.param({"code": "RATE_LIMITED", "retryAfter": 30}, 30, id="rate-limited"),
        pytest.param({"code": "TOO_MANY_REQUESTS", "retryAfter": "12.5"}, 12, id="too-many-requests"),
        pytest.param({"code": "RATE_LIMITED"}, None, id="missing"),
        pytest.param({"code": "RATE_LIMITED", "retryAfter": "soon"}, None, id="not-a-number"),
    ],
)
async def test_graphql_rate_limit_raises_rate_limit_error(extensions: dict[str, Any], expected: int | None) -> None:
    """A GraphQL rate-limit error code becomes a rate-limit error carrying retryAfter."""
    body = {"errors": [{"message": "slow down", "extensions": extensions}]}
    client, request = _client(_response(body=body))

    with pytest.raises(TibberPricesApiClientRateLimitError) as raised:
        await client.async_get_viewer_details()

    assert raised.value.retry_after == expected
    request.assert_awaited_once()


@pytest.mark.unit
async def test_failing_request_is_raised_once_without_sleeping() -> None:
    """A network failure is raised on the first attempt; the coordinator retries on its next update."""
    client, request = _client(aiohttp.ClientConnectionError("down"))

    with (
        patch("asyncio.sleep", new=AsyncMock()) as sleep,
        pytest.raises(TibberPricesApiClientCommunicationError),
    ):
        await client.async_get_viewer_details()

    request.assert_awaited_once()
    sleep.assert_not_awaited()


@pytest.mark.unit
@pytest.mark.parametrize(
    ("outcome", "unreachable"),
    [
        pytest.param(aiohttp.ClientConnectionError("down"), True, id="connection"),
        pytest.param(TimeoutError(), True, id="timeout"),
        pytest.param(_server_error(), False, id="http-500"),
        pytest.param(aiohttp.ClientSSLError(Mock(), OSError("certificate verify failed")), False, id="tls"),
    ],
)
async def test_only_a_silent_tibber_counts_as_unreachable(outcome: object, unreachable: bool) -> None:
    """No answer at all is unreachable; an error status from Tibber is an answer."""
    client, _ = _client(outcome)

    with pytest.raises(TibberPricesApiClientCommunicationError) as raised:
        await client.async_get_viewer_details()

    assert isinstance(raised.value, TibberPricesApiClientUnreachableError) is unreachable


@pytest.mark.unit
async def test_http_403_during_update_raises_update_failed() -> None:
    """A 403 from Tibber is retried on the next update instead of starting reauth."""
    client, _ = _client(_response(status=403))

    with pytest.raises(TibberPricesApiClientPermissionError) as raised:
        await client.async_get_viewer_details()

    with pytest.raises(UpdateFailed) as update_failed:
        await _manager().handle_api_error(raised.value)

    assert not isinstance(update_failed.value, ConfigEntryAuthFailed)
    assert update_failed.value.retry_after is None


@pytest.mark.unit
@pytest.mark.parametrize(
    ("retry_after", "expected"),
    [
        pytest.param(0, float(RATE_LIMIT_MIN_RETRY_AFTER), id="zero-raised-to-floor"),
        pytest.param(120, 120.0, id="within-bounds"),
        pytest.param(86400, UPDATE_INTERVAL.total_seconds(), id="capped-at-interval"),
        pytest.param(None, None, id="unknown-uses-interval"),
    ],
)
async def test_rate_limit_raises_update_failed_with_bounded_retry_after(
    retry_after: int | None, expected: float | None
) -> None:
    """The coordinator passes Tibber's wait on to Home Assistant, kept within sane bounds."""
    with pytest.raises(UpdateFailed) as raised:
        await _manager().handle_api_error(TibberPricesApiClientRateLimitError(retry_after))

    assert raised.value.retry_after == expected


@pytest.mark.unit
@pytest.mark.parametrize(
    ("error", "counted"),
    [
        pytest.param(TibberPricesApiClientRateLimitError(5), True, id="rate-limit"),
        pytest.param(TibberPricesApiClientCommunicationError("Rate limit 429"), False, id="text-only"),
    ],
)
async def test_rate_limit_errors_feed_the_repair_tracking(error: Exception, counted: bool) -> None:
    """Only a rate-limit error counts towards the rate-limit repair issue, whatever another error says."""
    coordinator = Mock(spec=TibberPricesDataUpdateCoordinator)
    coordinator._repair_manager = Mock(track_rate_limit_error=AsyncMock())  # noqa: SLF001

    await TibberPricesDataUpdateCoordinator._track_rate_limit_error(coordinator, error)  # noqa: SLF001

    assert coordinator._repair_manager.track_rate_limit_error.await_count == int(counted)  # noqa: SLF001


@pytest.mark.unit
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param("7", 7, id="string"),
        pytest.param(7.9, 7, id="float"),
        pytest.param(-3, 0, id="negative"),
        pytest.param("inf", None, id="infinite"),
        pytest.param(True, None, id="bool"),
    ],
)
def test_parse_retry_after(value: object, expected: int | None) -> None:
    """Retry-After values that are not a number of seconds are dropped."""
    assert parse_retry_after(value) == expected


@pytest.mark.unit
async def test_response_log_redacts_what_diagnostics_redact(caplog: pytest.LogCaptureFixture) -> None:
    """The debug log of a response hides the home's nickname, avatar and grid details, as diagnostics do."""
    home = {
        "id": "home-123",
        "appNickname": "Casa Rossi",
        "appAvatar": "avatar-secret",
        "meteringPointData": {"gridCompany": "Netz GmbH", "gridAreaCode": "AREA-9"},
    }
    client, _ = _client(_response(body={"data": {"viewer": {"userId": "user-7", "homes": [home]}}}))

    caplog.set_level(logging.DEBUG, logger="custom_components.tibber_prices.api.client.details")
    await client.async_get_viewer_details()

    assert "Received API response" in caplog.text
    for secret in ("user-7", "home-123", "Casa Rossi", "avatar-secret", "Netz GmbH", "AREA-9"):
        assert secret not in caplog.text
