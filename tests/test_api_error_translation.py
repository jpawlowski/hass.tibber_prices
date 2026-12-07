"""Test that API failures reach the user as translated Home Assistant errors."""

from datetime import timedelta
import logging
from unittest.mock import Mock

import pytest

from custom_components.tibber_prices.api.exceptions import (
    TibberPricesApiClientAuthenticationError,
    TibberPricesApiClientCommunicationError,
    TibberPricesApiClientError,
    TibberPricesApiClientPermissionError,
    TibberPricesApiClientUnreachableError,
)
from custom_components.tibber_prices.const import DOMAIN
from custom_components.tibber_prices.coordinator.price_data_manager import TibberPricesPriceDataManager
from custom_components.tibber_prices.utils.log_adapter import TibberPricesLogAdapter
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed, UpdateFailedUnreachable

_LOG = TibberPricesLogAdapter(logging.getLogger(__name__), "[Test]")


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
async def test_authentication_error_raises_translated_auth_failed() -> None:
    """A rejected token starts reauth with a translated message."""
    with pytest.raises(ConfigEntryAuthFailed) as raised:
        await _manager().handle_api_error(TibberPricesApiClientAuthenticationError("bad token"))

    assert raised.value.translation_domain == DOMAIN
    assert raised.value.translation_key == "invalid_access_token"


@pytest.mark.unit
@pytest.mark.parametrize(
    "error",
    [
        pytest.param(TibberPricesApiClientCommunicationError("timeout"), id="communication"),
        pytest.param(TibberPricesApiClientPermissionError("forbidden"), id="permission"),
        pytest.param(TibberPricesApiClientError("Unknown GraphQL error"), id="generic"),
    ],
)
async def test_other_errors_raise_translated_update_failed(error: TibberPricesApiClientError) -> None:
    """Every other API error retries with a translated message that carries the cause."""
    with pytest.raises(UpdateFailed) as raised:
        await _manager().handle_api_error(error)

    assert raised.value.translation_domain == DOMAIN
    assert raised.value.translation_key == "api_request_failed"
    assert raised.value.translation_placeholders == {"error": str(error)}
    assert not isinstance(raised.value, UpdateFailedUnreachable)


@pytest.mark.unit
async def test_unreachable_tibber_raises_update_failed_unreachable() -> None:
    """When Tibber does not answer at all, Home Assistant logs the first failure at info, not error."""
    error = TibberPricesApiClientUnreachableError("timeout")

    with pytest.raises(UpdateFailedUnreachable) as raised:
        await _manager().handle_api_error(error)

    assert raised.value.translation_key == "api_request_failed"
    assert raised.value.translation_placeholders == {"error": str(error)}
