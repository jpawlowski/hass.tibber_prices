"""How far the prices are known, as every action that searches a range says it."""

from datetime import datetime, timedelta
import sys
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.const import DOMAIN
from homeassistant.core import HomeAssistant

BERLIN = ZoneInfo("Europe/Berlin")
# Ten in the morning: tomorrow's prices come in the early afternoon
NOW = datetime(2026, 12, 29, 10, 0, tzinfo=BERLIN)
MIDNIGHT = datetime(2026, 12, 30, tzinfo=BERLIN)
DEADLINE = datetime(2026, 12, 30, 7, 0, tzinfo=BERLIN)

pytestmark = [pytest.mark.integration, pytest.mark.freeze_time("2026-12-29T09:00:00+00:00")]


@pytest.fixture
def published() -> dict[str, int]:
    """How many days from today on the source has published; change it to publish tomorrow."""
    return {"days": 1}


@pytest.fixture(autouse=True)
def morning(published: dict[str, int], monkeypatch: pytest.MonkeyPatch) -> None:
    """A source that answers with today only until tomorrow is published."""
    respond = sys.modules["tests.conftest"]._price_response  # noqa: SLF001 - The shared answer of the price queries.

    def answer(query_type: Any) -> dict[str, Any]:
        response = respond(query_type)
        price_info = response["viewer"]["home"]["currentSubscription"].get("priceInfo")
        if price_info and published["days"] < 2:
            price_info["tomorrow"] = []
        return response

    monkeypatch.setattr("tests.conftest._price_response", answer)


async def _call(hass: HomeAssistant, action: str, **data: Any) -> dict[str, Any]:
    response = await hass.services.async_call(DOMAIN, action, data, blocking=True, return_response=True)
    assert response is not None
    return dict(response)


RANGE_ACTIONS: dict[str, tuple[dict[str, Any], int]] = {
    # The call without the times, and how long the job takes in minutes
    "find_cheapest_block": ({"duration": {"hours": 2}}, 120),
    "find_most_expensive_block": ({"duration": {"hours": 2}}, 120),
    "find_cheapest_hours": ({"duration": {"hours": 3}}, 180),
    "find_most_expensive_hours": ({"duration": {"hours": 3}}, 180),
    "find_cheapest_schedule": (
        {"tasks": [{"name": "wash", "duration": {"hours": 2}}, {"name": "dry", "duration": {"hours": 1}}]},
        180,
    ),
    "plan_charging": (
        {"battery_capacity_kwh": 10, "current_soc_percent": 50, "target_soc_percent": 70, "max_charge_power_w": 2000},
        60,
    ),
}


@pytest.mark.parametrize("action", RANGE_ACTIONS)
@pytest.mark.usefixtures("init_integration")
async def test_says_that_the_night_is_still_unknown(hass: HomeAssistant, action: str) -> None:
    """Asked in the morning for tomorrow seven o'clock, the answer must not pretend to know the night."""
    data, minutes = RANGE_ACTIONS[action]
    response = await _call(hass, action, **data, must_finish_by=DEADLINE)

    assert response["prices_known_until"] == MIDNIGHT.isoformat()
    assert response["search_range_covered"] is False
    latest = datetime.fromisoformat(response["latest_start"])
    assert latest == DEADLINE - timedelta(minutes=minutes)


@pytest.mark.parametrize("action", RANGE_ACTIONS)
@pytest.mark.usefixtures("init_integration")
async def test_covered_within_the_known_prices(hass: HomeAssistant, action: str) -> None:
    """Up to midnight everything is known; without a deadline there is no latest start."""
    data, _ = RANGE_ACTIONS[action]
    response = await _call(hass, action, **data, search_end=MIDNIGHT)

    assert response["prices_known_until"] == MIDNIGHT.isoformat()
    assert response["search_range_covered"] is True
    assert response["latest_start"] is None


@pytest.mark.parametrize("published", [{"days": 2}])
async def test_covered_once_tomorrow_is_there(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """With tomorrow published the deadline lies within the known prices."""
    response = await _call(hass, "find_cheapest_block", duration={"hours": 2}, must_finish_by=DEADLINE)

    assert response["search_range_covered"] is True
    assert response["prices_known_until"] == (MIDNIGHT + timedelta(days=1)).isoformat()


CHARGE = {"battery_capacity_kwh": 10, "current_soc_percent": 50, "target_soc_percent": 70, "max_charge_power_w": 2000}


@pytest.mark.usefixtures("init_integration")
async def test_the_latest_start_is_for_the_whole_amount(hass: HomeAssistant) -> None:
    """A plan shortened or not made at all must not move the latest start to where only a part still fits."""
    # Far more than the hours until the deadline hold: nothing full can be planned
    response = await _call(
        hass,
        "plan_charging",
        **{**CHARGE, "target_soc_percent": 100, "max_charge_power_w": 200},
        must_finish_by=DEADLINE,
    )

    assert datetime.fromisoformat(response["latest_start"]) == DEADLINE - timedelta(hours=25)


@pytest.mark.usefixtures("init_integration")
async def test_the_latest_start_is_there_without_a_plan(hass: HomeAssistant) -> None:
    """With no price of the level asked for, the caller needs the latest start most."""
    response = await _call(
        hass, "plan_charging", **CHARGE, must_finish_by=DEADLINE, max_price_level="very_cheap", allow_relaxation=False
    )

    assert response["intervals_found"] is False
    assert datetime.fromisoformat(response["latest_start"]) == DEADLINE - timedelta(hours=1)


@pytest.mark.usefixtures("init_integration")
async def test_covered_up_to_the_deadline_of_the_charge(hass: HomeAssistant) -> None:
    """By six tonight is within today's prices, however far the search looks by default."""
    by_six = NOW.replace(hour=18)
    response = await _call(hass, "plan_charging", **CHARGE, must_reach_soc_percent=70, must_reach_by=by_six)

    assert response["search_range_covered"] is True
    assert datetime.fromisoformat(response["latest_start"]) == by_six - timedelta(hours=1)
