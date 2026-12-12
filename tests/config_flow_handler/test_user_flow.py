"""Adding a home and reauthenticating it, walked through Home Assistant's config flow interface."""

import logging
from typing import Any
from unittest.mock import AsyncMock

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.api import (
    TibberPricesApiClientAuthenticationError,
    TibberPricesApiClientCommunicationError,
    TibberPricesApiClientError,
    TibberPricesApiClientPermissionError,
    TibberPricesApiClientRateLimitError,
    TibberPricesApiClientUnreachableError,
)
from custom_components.tibber_prices.const import DOMAIN
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_ACCESS_TOKEN
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

API_ERRORS = [
    pytest.param(TibberPricesApiClientAuthenticationError("Invalid access token"), "auth", id="rejected-token"),
    pytest.param(TibberPricesApiClientUnreachableError("Connection failed"), "connection", id="unreachable"),
    pytest.param(TibberPricesApiClientRateLimitError(60), "rate_limited", id="rate-limited"),
    pytest.param(TibberPricesApiClientCommunicationError("Bad gateway"), "service_error", id="server-error"),
    pytest.param(TibberPricesApiClientPermissionError("Forbidden"), "service_error", id="forbidden"),
    pytest.param(TibberPricesApiClientError("Bad request"), "service_error", id="other-api-error"),
]


async def _submit_token(hass: HomeAssistant, token: str) -> dict[str, Any]:
    """Start a flow from the integration page and submit a token."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "new_token"
    return dict(await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_ACCESS_TOKEN: token}))


@pytest.mark.integration
@pytest.mark.usefixtures("mock_api", "mock_setup_entry")
async def test_user_flow_creates_an_entry_for_the_selected_home(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """A valid token lists the account's homes, and picking one creates the entry the shared fixture mirrors."""
    result = await _submit_token(hass, config_entry.data[CONF_ACCESS_TOKEN])
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "select_home"

    result = dict(
        await hass.config_entries.flow.async_configure(result["flow_id"], {"home_id": config_entry.data["home_id"]})
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == config_entry.title
    assert result["data"] == dict(config_entry.data)
    assert result["options"] == dict(config_entry.options)
    assert result["result"].unique_id == config_entry.unique_id


@pytest.mark.integration
@pytest.mark.usefixtures("mock_api")
async def test_user_flow_keeps_the_account_out_of_the_debug_log(
    hass: HomeAssistant, config_entry: MockConfigEntry, caplog: pytest.LogCaptureFixture
) -> None:
    """Checking a token logs no address or login, even at debug level."""
    caplog.set_level(logging.DEBUG, logger="custom_components.tibber_prices")

    result = await _submit_token(hass, config_entry.data[CONF_ACCESS_TOKEN])

    assert result["step_id"] == "select_home"
    assert "Teststraße" not in caplog.text
    assert config_entry.data["user_login"] not in caplog.text


@pytest.mark.integration
@pytest.mark.parametrize(("error", "expected"), API_ERRORS)
async def test_user_flow_shows_api_errors_on_the_token_form(
    hass: HomeAssistant, mock_api: AsyncMock, error: Exception, expected: str
) -> None:
    """A failed token check keeps the user on the token form with the matching error."""
    mock_api.side_effect = error

    result = await _submit_token(hass, "token")

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "new_token"
    assert result["errors"] == {"base": expected}


@pytest.mark.integration
@pytest.mark.usefixtures("mock_setup_entry")
async def test_user_flow_recovers_after_an_api_error(hass: HomeAssistant, mock_api: AsyncMock) -> None:
    """Once the API answers again, the same flow goes on to the home selection."""
    side_effect = mock_api.side_effect
    mock_api.side_effect = TibberPricesApiClientUnreachableError("Connection failed")
    result = await _submit_token(hass, "token")
    assert result["errors"] == {"base": "connection"}

    mock_api.side_effect = side_effect
    result = dict(await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_ACCESS_TOKEN: "token"}))

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "select_home"


@pytest.mark.integration
async def test_user_flow_turns_an_unexpected_error_into_unknown(hass: HomeAssistant, mock_api: AsyncMock) -> None:
    """An exception nobody planned for keeps the user on the token form with the 'unknown' error."""
    mock_api.side_effect = RuntimeError("boom")

    result = await _submit_token(hass, "token")

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "unknown"}


@pytest.mark.integration
@pytest.mark.parametrize(
    ("subscription", "expected"),
    [
        pytest.param(None, "no_active_subscription", id="no-contract"),
        pytest.param(
            {
                "id": "s",
                "status": "ended",
                "validFrom": "2020-01-01T00:00:00+01:00",
                "validTo": "2021-01-01T00:00:00+01:00",
            },
            "subscription_expired",
            id="ended-contract",
        ),
    ],
)
@pytest.mark.usefixtures("mock_api")
async def test_user_flow_refuses_a_home_without_a_running_contract(
    hass: HomeAssistant, tibber_viewer: dict[str, Any], subscription: dict[str, Any] | None, expected: str
) -> None:
    """A home whose contract never started or has ended cannot be added."""
    [home] = tibber_viewer["homes"]
    home["currentSubscription"] = subscription
    result = await _submit_token(hass, "token")

    result = dict(await hass.config_entries.flow.async_configure(result["flow_id"], {"home_id": home["id"]}))

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "select_home"
    assert result["errors"] == {"home_id": expected}
    assert hass.config_entries.async_entries(DOMAIN) == []


@pytest.mark.integration
@pytest.mark.usefixtures("mock_api")
async def test_user_flow_aborts_when_every_home_is_configured(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Reusing the account of an existing entry whose only home is already set up aborts as already configured."""
    config_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "account_choice"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"account_choice": config_entry.entry_id}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert hass.config_entries.async_entries(DOMAIN) == [config_entry]


@pytest.mark.integration
async def test_reauth_stores_the_new_token_and_reloads_the_entry(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A new token that reaches the entry's home replaces the old one, and the entry loads again with it."""
    result = await init_integration.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_ACCESS_TOKEN: "new-token"})
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert init_integration.data[CONF_ACCESS_TOKEN] == "new-token"
    assert init_integration.state is ConfigEntryState.LOADED


@pytest.mark.integration
@pytest.mark.parametrize(
    ("error", "expected"), [*API_ERRORS, pytest.param(RuntimeError("boom"), "unknown", id="unexpected-error")]
)
async def test_reauth_shows_api_errors_and_keeps_the_old_token(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_api: AsyncMock, error: Exception, expected: str
) -> None:
    """A failed token check keeps the reauth form open and the entry's token unchanged."""
    config_entry.add_to_hass(hass)
    old_token = config_entry.data[CONF_ACCESS_TOKEN]
    mock_api.side_effect = error
    result = await config_entry.start_reauth_flow(hass)

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_ACCESS_TOKEN: "new-token"})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert result["errors"] == {"base": expected}
    assert config_entry.data[CONF_ACCESS_TOKEN] == old_token
