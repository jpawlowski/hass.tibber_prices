"""The search actions count an hourly price from before 2025-10-01 as four quarter hours."""

import base64
from datetime import UTC, datetime, timedelta
import re
from typing import Any
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.api.queries import TibberPricesQueryType
from custom_components.tibber_prices.const import DOMAIN
from homeassistant.core import HomeAssistant

pytestmark = [
    pytest.mark.integration,
    pytest.mark.freeze_time("2026-12-06T11:00:00+00:00"),
    pytest.mark.usefixtures("hourly_history"),
]

BERLIN = ZoneInfo("Europe/Berlin")
DAY = datetime(2025, 9, 10, tzinfo=BERLIN)
CHANGE = datetime(2025, 10, 1, tzinfo=BERLIN)


def _price(start: datetime) -> float:
    """Cheap from 03:00 to 05:00 and at 13:00, expensive at 18:00; cheap from 23:00 to 00:30 around the change."""
    if start.date() >= CHANGE.date() - timedelta(days=1):
        return 0.05 if CHANGE - timedelta(hours=1) <= start < CHANGE + timedelta(minutes=30) else 0.30
    return {3: 0.10, 4: 0.12, 13: 0.14, 18: 0.50}.get(start.hour, 0.30)


@pytest.fixture
def hourly_history(mock_api: AsyncMock) -> None:
    """Answer range queries with hourly prices before 2025-10-01 and quarter-hourly ones after it."""
    answer = mock_api.side_effect
    history = []
    start = datetime(2025, 9, 9, tzinfo=BERLIN).astimezone(UTC)
    while start < datetime(2025, 10, 3, tzinfo=BERLIN):
        local = start.astimezone(BERLIN)
        history.append((start, {"startsAt": local.isoformat(), "total": _price(local), "level": "NORMAL"}))
        start += timedelta(minutes=15 if start >= CHANGE else 60)

    async def ranged(client: Any, data: Any = None, headers: Any = None, query_type: Any = None) -> dict[str, Any]:
        if query_type is not TibberPricesQueryType.PRICE_INFO_RANGE:
            return await answer(client, data, headers, query_type)
        match = re.search(r'first:(\d+), after: "([^"]+)"', data["query"])
        assert match is not None
        cursor = datetime.fromisoformat(base64.b64decode(match[2]).decode())
        nodes = [dict(node) for moment, node in history if moment >= cursor][: int(match[1])]
        prices = {"pageInfo": {"count": len(nodes), "endCursor": None}, "edges": [{"node": node} for node in nodes]}
        return {"viewer": {"home": {"id": "home-1", "currentSubscription": {"priceInfoRange": prices}}}}

    mock_api.side_effect = ranged


async def _call(
    hass: HomeAssistant, entry: MockConfigEntry, action: str, start: datetime, end: datetime, **data: Any
) -> dict[str, Any]:
    response = await hass.services.async_call(
        DOMAIN,
        action,
        {"entry_id": entry.entry_id, "search_start": start, "search_end": end, **data},
        blocking=True,
        return_response=True,
    )
    assert response is not None
    return dict(response)


def _assert_quarter_hours(intervals: list[dict[str, Any]], *spans: tuple[datetime, datetime]) -> None:
    """Check that the intervals are the quarter hours of the spans, each at the price of its hour in ct."""
    expected = []
    for start, end in spans:
        moment = start.astimezone(UTC)
        while moment < end:
            expected.append(moment)
            moment += timedelta(minutes=15)
    assert [datetime.fromisoformat(each["starts_at"]) for each in intervals] == expected
    assert [
        datetime.fromisoformat(each["ends_at"]) - datetime.fromisoformat(each["starts_at"]) for each in intervals
    ] == [timedelta(minutes=15)] * len(expected)
    assert [each["price"] for each in intervals] == pytest.approx(
        [_price(m.astimezone(BERLIN)) * 100 for m in expected]
    )


def _at(hour: int, minute: int = 0) -> datetime:
    return DAY.replace(hour=hour, minute=minute)


@pytest.mark.parametrize("days", [1, 10])
async def test_cheapest_block(hass: HomeAssistant, init_integration: MockConfigEntry, days: int) -> None:
    """Two hours are two hours, and 1 kW costs two kilowatt hours."""
    start = DAY + timedelta(days=1 - days)
    start = max(start, datetime(2025, 9, 9, tzinfo=BERLIN))
    response = await _call(
        hass, init_integration, "find_cheapest_block", start, DAY + timedelta(days=days), duration={"hours": 2}
    )

    window = response["window"]
    assert response["duration_minutes"] == 120
    assert response["relaxation_applied"] is False
    first = datetime.fromisoformat(window["start"])
    assert (first.hour, first.minute) == (3, 0)
    assert datetime.fromisoformat(window["end"]) - first == timedelta(hours=2)
    _assert_quarter_hours(window["intervals"], (first, first + timedelta(hours=2)))
    assert window["price_mean"] == pytest.approx(11)
    assert window["estimated_total_cost"] == pytest.approx(22)


async def test_cheapest_block_with_a_power_profile(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """The load of each quarter hour is counted for a quarter hour."""
    profile = [2000, 2000, 2000, 2000, 400, 400, 400, 400]
    response = await _call(
        hass,
        init_integration,
        "find_cheapest_block",
        DAY,
        DAY + timedelta(days=1),
        duration={"hours": 2},
        power_profile=profile,
    )

    assert response["window"]["start"] == _at(3).isoformat()
    assert response["window"]["estimated_load_kwh"] == pytest.approx(2.4)
    assert response["window"]["estimated_total_cost"] == pytest.approx(2 * 10 + 0.4 * 12)


async def test_most_expensive_block(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """The most expensive hour is found as a whole."""
    end = DAY + timedelta(days=1)
    response = await _call(hass, init_integration, "find_most_expensive_block", DAY, end, duration={"hours": 1})

    _assert_quarter_hours(response["window"]["intervals"], (_at(18), _at(19)))


@pytest.mark.parametrize("minimum", [{}, {"min_segment_duration": {"hours": 1}}])
async def test_cheapest_hours(hass: HomeAssistant, init_integration: MockConfigEntry, minimum: dict[str, Any]) -> None:
    """Three hours are the three cheapest hours, not twelve pieces of different hours."""
    response = await _call(
        hass,
        init_integration,
        "find_cheapest_hours",
        DAY,
        DAY + timedelta(days=1),
        duration={"hours": 3},
        **minimum,
    )

    schedule = response["schedule"]
    intervals = [interval for segment in schedule["segments"] for interval in segment["intervals"]]
    _assert_quarter_hours(intervals, (_at(3), _at(5)), (_at(13), _at(14)))
    assert [segment["duration_minutes"] for segment in schedule["segments"]] == [120, 60]
    assert schedule["total_minutes"] == 180
    assert schedule["estimated_total_cost"] == pytest.approx(36)


async def test_cheapest_schedule(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Each task gets a contiguous window of its real length."""
    tasks = [{"name": "long", "duration": {"hours": 2}}, {"name": "short", "duration": {"hours": 1}}]
    response = await _call(hass, init_integration, "find_cheapest_schedule", DAY, DAY + timedelta(days=1), tasks=tasks)

    assert response["all_tasks_scheduled"] is True
    long, short = response["tasks"]
    _assert_quarter_hours(long["intervals"], (_at(3), _at(5)))
    _assert_quarter_hours(short["intervals"], (_at(13), _at(14)))
    assert response["total_estimated_cost"] == pytest.approx(36)


async def test_charging_plan(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Eight kilowatt hours at 4 kW take the two cheapest hours."""
    response = await _call(
        hass,
        init_integration,
        "plan_charging",
        DAY,
        DAY + timedelta(days=1),
        current_soc_kwh=0,
        target_soc_kwh=8,
        max_charge_power_w=4000,
    )

    charging = response["charging"]
    assert charging["total_duration_minutes"] == 120
    assert charging["total_energy_kwh"] == pytest.approx(8)
    assert charging["total_cost"] == pytest.approx(4 * 10 + 4 * 12)
    assert charging["avg_price_per_kwh"] == pytest.approx(11)


async def test_block_across_the_change_to_quarter_hours(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """The last hour of September joins the first quarter hours of October."""
    response = await _call(
        hass,
        init_integration,
        "find_cheapest_block",
        CHANGE - timedelta(days=1),
        CHANGE + timedelta(days=1),
        duration={"minutes": 90},
    )

    window = (CHANGE - timedelta(hours=1), CHANGE + timedelta(minutes=30))
    _assert_quarter_hours(response["window"]["intervals"], window)
    assert response["window"]["estimated_total_cost"] == pytest.approx(7.5)


async def test_range_that_begins_and_ends_within_an_hour(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Only the quarter hours inside the range count, those of its first hour included."""
    response = await _call(
        hass, init_integration, "find_cheapest_block", _at(3, 15), _at(4, 30), duration={"minutes": 75}
    )

    _assert_quarter_hours(response["window"]["intervals"], (_at(3, 15), _at(4, 30)))


async def test_get_price_returns_the_prices_as_tibber_has_them(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """The raw prices stay hourly."""
    response = await hass.services.async_call(
        DOMAIN,
        "get_price",
        {"entry_id": init_integration.entry_id, "start_time": DAY, "end_time": DAY + timedelta(days=1)},
        blocking=True,
        return_response=True,
    )

    assert response is not None
    assert response["interval_count"] == 24
