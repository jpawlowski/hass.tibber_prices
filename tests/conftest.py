"""Shared test fixtures."""

from collections.abc import AsyncIterator, Iterator
import copy
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import pytest
from pytest_homeassistant.common import MockConfigEntry, load_json_array_fixture

from custom_components.tibber_prices.api import TibberPricesApiClient
from custom_components.tibber_prices.api.queries import TibberPricesQueryType
from custom_components.tibber_prices.config_flow_handler import TibberPricesConfigFlowHandler
from custom_components.tibber_prices.const import DOMAIN, get_default_options
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_ACCESS_TOKEN
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

TEST_TOKEN = "test-access-token"
TEST_USER_ID = "user-1"
TEST_HOME_ID = "home-1"
TEST_HOME_TIME_ZONE = "Europe/Berlin"

TEST_HOME: dict[str, Any] = {
    "id": TEST_HOME_ID,
    "type": "HOUSE",
    "appNickname": None,
    "timeZone": TEST_HOME_TIME_ZONE,
    "address": {
        "address1": "Teststraße 1",
        "postalCode": "10115",
        "city": "BERLIN",
        "country": "DE",
    },
    "meteringPointData": {"gridCompany": "Test Grid", "priceAreaCode": "DE", "estimatedAnnualConsumption": 3500},
    "currentSubscription": {
        "id": "subscription-1",
        "status": "running",
        "validFrom": "2024-01-01T00:00:00+01:00",
        "validTo": None,
        "priceInfo": {"current": {"currency": "EUR"}},
    },
    "features": {"realTimeConsumptionEnabled": False},
}

TEST_VIEWER: dict[str, Any] = {
    "userId": TEST_USER_ID,
    "name": "Test User",
    "login": "test@example.com",
    "accountType": ["tibber"],
    "homes": [TEST_HOME],
}


def _intervals(first_day: datetime, days: int) -> list[dict[str, Any]]:
    """Quarter-hourly prices for whole days, starting at the midnight given."""
    intervals = []
    for index in range(days * 96):
        starts_at = first_day + timedelta(minutes=15 * index)
        total = round(0.20 + 0.10 * ((index % 96) / 96), 4)
        intervals.append(
            {
                "startsAt": starts_at.isoformat(),
                "total": total,
                "energy": round(total * 0.6, 4),
                "tax": round(total * 0.4, 4),
                "level": "NORMAL",
            }
        )
    return intervals


def _price_response(query_type: TibberPricesQueryType) -> dict[str, Any]:
    """Answer a price query with four days of prices around today in the home's time zone."""
    today = dt_util.now(ZoneInfo(TEST_HOME_TIME_ZONE)).replace(hour=0, minute=0, second=0, microsecond=0)
    history = _intervals(today - timedelta(days=2), 2)
    if query_type is TibberPricesQueryType.PRICE_INFO_RANGE:
        subscription: dict[str, Any] = {
            "priceInfoRange": {
                "pageInfo": {"count": len(history), "hasNextPage": False, "endCursor": None},
                "edges": [{"node": node} for node in history],
            }
        }
    else:
        subscription = {
            "priceInfoRange": {"pageInfo": {"count": len(history)}, "edges": [{"node": node} for node in history]},
            "priceInfo": {"today": _intervals(today, 1), "tomorrow": _intervals(today + timedelta(days=1), 1)},
        }
    return {"viewer": {"home": {"id": TEST_HOME_ID, "currentSubscription": subscription}}}


@pytest.fixture
def berlin() -> Iterator[ZoneInfo]:
    """Run a test in Europe/Berlin (DST), then restore the default time zone."""
    previous = dt_util.get_default_time_zone()
    zone = ZoneInfo("Europe/Berlin")
    dt_util.set_default_time_zone(zone)
    yield zone
    dt_util.set_default_time_zone(previous)


@pytest.fixture
def prices_2026_12_06() -> list[dict]:
    """The quarter-hour prices of 2026-12-06 in Germany: a flat day with one evening peak around 17:00-20:30."""
    start = datetime(2026, 12, 6, tzinfo=ZoneInfo("Europe/Berlin"))
    return [
        {"startsAt": start + timedelta(minutes=15 * i), "total": price / 100, "level": "NORMAL"}
        for i, price in enumerate(load_json_array_fixture("prices_2026_12_06.json"))
    ]


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """A config entry for one home, shaped as the config flow creates it; not yet added to hass."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Teststraße 1, Berlin",
        unique_id=f"{TEST_USER_ID}_{TEST_HOME_ID}",
        version=TibberPricesConfigFlowHandler.VERSION,
        minor_version=TibberPricesConfigFlowHandler.MINOR_VERSION,
        data={
            CONF_ACCESS_TOKEN: TEST_TOKEN,
            "home_id": TEST_HOME_ID,
            "home_data": TEST_HOME,
            "homes": [TEST_HOME],
            "user_login": TEST_VIEWER["login"],
        },
        options=get_default_options("EUR"),
    )


@pytest.fixture
def tibber_viewer() -> dict[str, Any]:
    """The account ``mock_api`` answers the account query with; change it before the query to vary the answer."""
    return copy.deepcopy(TEST_VIEWER)


@pytest.fixture
def mock_api(tibber_viewer: dict[str, Any]) -> Iterator[AsyncMock]:
    """
    Replace the API client's lowest request method, so every import site and the payload handling stay real.

    The default answers the account query with ``tibber_viewer`` and every price query with four days of prices;
    set ``side_effect`` to an exception to fail every query.
    """

    async def answer(
        _client: TibberPricesApiClient,
        data: dict | None = None,
        headers: dict | None = None,
        query_type: TibberPricesQueryType = TibberPricesQueryType.USER,
    ) -> dict[str, Any]:
        if query_type is TibberPricesQueryType.USER:
            return {"viewer": tibber_viewer}
        return _price_response(query_type)

    with patch.object(TibberPricesApiClient, "_api_wrapper", autospec=True, side_effect=answer) as api_wrapper:
        yield api_wrapper


@pytest.fixture
def mock_setup_entry() -> Iterator[AsyncMock]:
    """Skip setting up the entry a config flow creates, for flow tests that should not depend on setup."""
    with patch("custom_components.tibber_prices.async_setup_entry", return_value=True) as setup_entry:
        yield setup_entry


@pytest.fixture(autouse=True)
def keep_blueprints_out_of_the_test_config() -> Iterator[None]:
    """Setup installs blueprints into the config directory, which the tests share."""
    with (
        patch("custom_components.tibber_prices.install_blueprints", return_value=False),
        patch("custom_components.tibber_prices.remove_blueprints"),
    ):
        yield


@pytest.fixture
async def init_integration(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_api: AsyncMock,
) -> AsyncIterator[MockConfigEntry]:
    """Set up ``config_entry`` with ``mock_api`` active, return it loaded, and unload it afterwards."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    yield config_entry
    if config_entry.state is ConfigEntryState.LOADED:
        await hass.config_entries.async_unload(config_entry.entry_id)
        await hass.async_block_till_done()
