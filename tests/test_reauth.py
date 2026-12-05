"""Tests for reauthentication with more than one Tibber account."""

from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.const import DOMAIN
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import CONF_ACCESS_TOKEN
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

INTEGRATION = "custom_components.tibber_prices"
VALIDATE = f"{INTEGRATION}.config_flow_handler.user_flow.validate_api_token"


def _add_entry(hass: HomeAssistant, entry_id: str, home_id: str, token: str | None) -> MockConfigEntry:
    """Add an entry for one home, with the token of its own account."""
    data = {"home_id": home_id}
    if token is not None:
        data[CONF_ACCESS_TOKEN] = token
    entry = MockConfigEntry(domain=DOMAIN, entry_id=entry_id, unique_id=f"user_{entry_id}_{home_id}", data=data)
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
def two_accounts(hass: HomeAssistant) -> tuple[MockConfigEntry, MockConfigEntry]:
    """Two homes of two different Tibber accounts."""
    return (
        _add_entry(hass, "account_a", "home_a", "old_token_a"),
        _add_entry(hass, "account_b", "home_b", "token_b"),
    )


@pytest.mark.integration
async def test_reauth_succeeds_when_the_token_reaches_only_its_own_home(
    hass: HomeAssistant, two_accounts: tuple[MockConfigEntry, MockConfigEntry], caplog: pytest.LogCaptureFixture
) -> None:
    """A new token of account A updates and reloads entry A, although it cannot reach the home of account B."""
    entry_a, entry_b = two_accounts
    entry_a.add_update_listener(AsyncMock())
    result = await entry_a.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"

    with (
        patch(VALIDATE, AsyncMock(return_value={"homes": [{"id": "home_a"}]})),
        patch(f"{INTEGRATION}.async_setup_entry", AsyncMock(return_value=True)),
        patch(f"{INTEGRATION}.async_unload_entry", AsyncMock(return_value=True)),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_ACCESS_TOKEN: "new_token_a"})
        await hass.async_block_till_done()

        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == "reauth_successful"
        assert entry_a.data[CONF_ACCESS_TOKEN] == "new_token_a"
        assert entry_b.data[CONF_ACCESS_TOKEN] == "token_b"
        assert entry_a.state is ConfigEntryState.LOADED
        assert "has an update listener" not in caplog.text

        for entry in two_accounts:
            await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.integration
async def test_reauth_rejects_a_token_without_access_to_the_home(
    hass: HomeAssistant, two_accounts: tuple[MockConfigEntry, MockConfigEntry]
) -> None:
    """A token that cannot reach the entry's own home is refused, and the entry keeps its token."""
    entry_a, _ = two_accounts
    result = await entry_a.start_reauth_flow(hass)

    with patch(VALIDATE, AsyncMock(return_value={"homes": [{"id": "home_b"}]})):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_ACCESS_TOKEN: "token_b"})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "missing_homes"}
    assert entry_a.data[CONF_ACCESS_TOKEN] == "old_token_a"


@pytest.mark.integration
async def test_an_entry_without_token_never_borrows_another_accounts_token(hass: HomeAssistant) -> None:
    """An entry without its own token asks for reauthentication instead of using the token of another entry."""
    _add_entry(hass, "account_b", "home_b", "token_b")
    entry = _add_entry(hass, "account_a", "home_a", None)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert [flow["context"]["entry_id"] for flow in hass.config_entries.flow.async_progress_by_handler(DOMAIN)] == [
        entry.entry_id
    ]
    assert all(
        flow["context"]["source"] == SOURCE_REAUTH
        for flow in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    )
