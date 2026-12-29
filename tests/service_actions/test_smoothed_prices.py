"""The find actions choose by smoothed prices and answer with the real ones."""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.api.queries import TibberPricesQueryType
from custom_components.tibber_prices.const import DOMAIN
from homeassistant.core import HomeAssistant

pytestmark = [pytest.mark.integration, pytest.mark.freeze_time("2026-12-06T11:00:00+00:00")]

TOMORROW = datetime(2026, 12, 7, tzinfo=ZoneInfo("Europe/Berlin"))
SPIKE = (TOMORROW + timedelta(hours=3)).isoformat()
SPIKE_OF_TWO_BLOCKS = (TOMORROW + timedelta(hours=5)).isoformat()


def _price(starts_at: str) -> float:
    """
    A cheap block from 02:00 to 04:00 with one spike at 03:00; the extremes of the night lie before it.

    A spike this large is smoothed only close to the end of the search range.
    """
    start = datetime.fromisoformat(starts_at)
    prices = {(0, 30): 0.10, (1, 0): 0.45, (3, 0): 0.35}
    return prices.get((start.hour, start.minute), 0.20 if start.hour in (2, 3) else 0.40)


def _two_blocks(starts_at: str) -> float:
    """
    Two cheap blocks: from 04:00 to 06:00 at 0.20 with a spike at 05:00, and from 01:00 to 03:00 at 0.21.

    With the spike smoothed the later block is the cheapest one, at real prices the earlier one is.
    """
    start = datetime.fromisoformat(starts_at)
    prices = {(0, 15): 0.10, (3, 30): 0.45, (5, 0): 0.35}
    return prices.get((start.hour, start.minute), {1: 0.21, 2: 0.21, 4: 0.20, 5: 0.20}.get(start.hour, 0.40))


def _two_blocks_mirrored(starts_at: str) -> float:
    """The same night for the most expensive hours, with a dip instead of the spike."""
    return round(0.60 - _two_blocks(starts_at), 2)


def _replace_prices(mock_api: AsyncMock, price: Callable[[str], float]) -> None:
    """Replace every price of the simulated API."""
    answer: Callable[..., Any] = mock_api.side_effect

    async def replaced(client: Any, data: Any = None, headers: Any = None, query_type: Any = None) -> dict[str, Any]:
        response = await answer(client, data, headers, query_type)
        if query_type is TibberPricesQueryType.USER:
            return response
        subscription = response["viewer"]["home"]["currentSubscription"]
        prices = subscription.get("priceInfo", {"today": [], "tomorrow": []})
        nodes = [edge["node"] for edge in subscription["priceInfoRange"]["edges"]]
        for node in [*nodes, *prices["today"], *prices["tomorrow"]]:
            node["total"] = price(node["startsAt"])
        return response

    mock_api.side_effect = replaced


@pytest.fixture
def prices_with_a_spike(mock_api: AsyncMock) -> None:
    """Answer with the night of ``_price``."""
    _replace_prices(mock_api, _price)


@pytest.fixture
def prices_with_two_blocks(mock_api: AsyncMock, request: pytest.FixtureRequest) -> None:
    """Answer with the night of the price function given as parameter."""
    _replace_prices(mock_api, request.param)


async def _call(hass: HomeAssistant, entry: MockConfigEntry, action: str, data: dict[str, Any]) -> dict[str, Any]:
    response = await hass.services.async_call(
        DOMAIN,
        action,
        {"entry_id": entry.entry_id, "search_start": TOMORROW, "search_end": TOMORROW + timedelta(hours=4), **data},
        blocking=True,
        return_response=True,
    )
    assert response is not None
    assert "_smoothed" not in str(response)
    assert "_original" not in str(response)
    assert "_sort_total" not in str(response)
    return dict(response)


def _assert_real(result: dict[str, Any], intervals: list[dict[str, Any]]) -> None:
    """Check the prices of the intervals and every figure calculated from them against the real prices, in ct."""
    real = [_price(interval["starts_at"]) * 100 for interval in intervals]
    assert SPIKE in [interval["starts_at"] for interval in intervals]
    assert [interval["price"] for interval in intervals] == pytest.approx(real)
    assert result["price_mean"] == pytest.approx(sum(real) / len(real), abs=1e-3)
    assert result["price_min"] == pytest.approx(min(real))
    assert result["price_max"] == pytest.approx(max(real))
    assert result["price_spread"] == pytest.approx(max(real) - min(real))
    assert result["estimated_total_cost"] == pytest.approx(sum(real) / 4, abs=1e-3)


@pytest.mark.usefixtures("prices_with_a_spike")
async def test_cheapest_block_reports_real_prices(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """The block with the spike is still the cheapest one, at what it really costs."""
    response = await _call(hass, init_integration, "find_cheapest_block", {"duration": {"hours": 2}})

    window = response["window"]
    assert window["start"] == (TOMORROW + timedelta(hours=2)).isoformat()
    _assert_real(window, window["intervals"])
    comparison = response["price_comparison"]
    assert comparison["price_difference"] == pytest.approx(
        comparison["comparison_price_mean"] - window["price_mean"], abs=1e-3
    )


@pytest.mark.usefixtures("prices_with_a_spike")
@pytest.mark.parametrize("minimum", [{}, {"min_segment_duration": {"hours": 1}}])
async def test_cheapest_hours_report_real_prices(
    hass: HomeAssistant, init_integration: MockConfigEntry, minimum: dict[str, Any]
) -> None:
    """The schedule, its segments and the comparison count the spike at its real price."""
    response = await _call(hass, init_integration, "find_cheapest_hours", {"duration": {"minutes": 135}, **minimum})

    schedule = response["schedule"]
    _assert_real(schedule, [interval for segment in schedule["segments"] for interval in segment["intervals"]])
    for segment in schedule["segments"]:
        prices = [_price(interval["starts_at"]) * 100 for interval in segment["intervals"]]
        assert segment["price_mean"] == pytest.approx(sum(prices) / len(prices), abs=1e-3)
    comparison = response["price_comparison"]
    assert comparison["price_difference"] == pytest.approx(
        comparison["comparison_price_mean"] - schedule["price_mean"], abs=1e-3
    )


@pytest.mark.usefixtures("prices_with_a_spike")
async def test_cheapest_schedule_reports_real_prices(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Each task and the total cost count the spike at its real price."""
    tasks = [{"name": "dishwasher", "duration": {"hours": 2}}]
    response = await _call(hass, init_integration, "find_cheapest_schedule", {"tasks": tasks})

    task = response["tasks"][0]
    assert task["start"] == (TOMORROW + timedelta(hours=2)).isoformat()
    _assert_real(task, task["intervals"])
    assert response["total_estimated_cost"] == task["estimated_total_cost"]
    comparison = task["price_comparison"]
    assert comparison["price_difference"] == pytest.approx(
        comparison["comparison_price_mean"] - task["price_mean"], abs=1e-3
    )


@pytest.mark.usefixtures("prices_with_a_spike")
async def test_distance_from_the_average_counts_real_prices(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A block that is far enough below the average only with the smoothed price does not pass."""
    real_mean = (7 * 0.20 + 0.35) / 8
    average = sum(_price((TOMORROW + timedelta(minutes=15 * index)).isoformat()) for index in range(16)) / 16
    smoothed_distance, real_distance = ((average - mean) / average * 100 for mean in (0.20, real_mean))
    distance = round((smoothed_distance + real_distance) / 2, 1)
    assert real_distance < distance < smoothed_distance

    response = await _call(
        hass,
        init_integration,
        "find_cheapest_block",
        {"duration": {"hours": 2}, "min_distance_from_avg": distance, "allow_relaxation": False},
    )

    assert response["window_found"] is False
    assert response["reason"] == "window_above_distance_threshold"


@pytest.mark.usefixtures("prices_with_a_spike")
async def test_charging_plan_reports_real_prices(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """The plan charges through the spike and pays its real price."""
    data = {"current_soc_kwh": 0, "target_soc_kwh": 9, "max_charge_power_w": 4000}
    response = await _call(hass, init_integration, "plan_charging", data)

    charging = response["charging"]
    intervals = [interval for segment in charging["schedule"]["segments"] for interval in segment["intervals"]]
    assert SPIKE in [interval["starts_at"] for interval in intervals]
    assert [interval["price"] for interval in intervals] == pytest.approx(
        [_price(interval["starts_at"]) * 100 for interval in intervals]
    )
    cost = sum(_price(interval["starts_at"]) * 100 * interval["grid_energy_kwh"] for interval in intervals)
    assert charging["total_cost"] == pytest.approx(cost, abs=1e-3)


@pytest.mark.parametrize("allow_relaxation", [False, True])
@pytest.mark.parametrize(
    ("prices_with_two_blocks", "action", "data", "found"),
    [
        (_two_blocks, "find_cheapest_block", {"duration": {"hours": 2}, "min_distance_from_avg": 19}, "window_found"),
        (
            _two_blocks,
            "find_cheapest_hours",
            {"duration": {"hours": 2}, "min_segment_duration": {"hours": 1}, "min_distance_from_avg": 19},
            "intervals_found",
        ),
        (
            _two_blocks,
            "plan_charging",
            {"current_soc_kwh": 0, "target_soc_kwh": 9, "max_charge_power_w": 4000, "min_distance_from_avg": 25},
            "intervals_found",
        ),
        (
            _two_blocks_mirrored,
            "find_most_expensive_block",
            {"duration": {"hours": 2}, "min_distance_from_avg": 15.5},
            "window_found",
        ),
        (
            _two_blocks_mirrored,
            "find_most_expensive_hours",
            {"duration": {"hours": 2}, "min_segment_duration": {"hours": 1}, "min_distance_from_avg": 15.5},
            "intervals_found",
        ),
    ],
    indirect=["prices_with_two_blocks"],
)
async def test_choice_that_misses_the_distance_gives_way_to_one_that_keeps_it(
    hass: HomeAssistant,
    prices_with_two_blocks: None,
    init_integration: MockConfigEntry,
    action: str,
    data: dict[str, Any],
    found: str,
    allow_relaxation: bool,
) -> None:
    """The smoothed choice is too close to the average at real prices, another one is not: no relaxation needed."""
    night = {"search_end": TOMORROW + timedelta(hours=6), "allow_relaxation": allow_relaxation}

    response = await _call(hass, init_integration, action, {**data, **night})
    without_distance = {key: value for key, value in data.items() if key != "min_distance_from_avg"}
    unlimited = await _call(hass, init_integration, action, {**without_distance, **night})

    assert response[found] is True
    assert response["relaxation_applied"] is False
    assert f"'starts_at': '{SPIKE_OF_TWO_BLOCKS}'" not in str(response)
    # Without a distance to keep, the smoothed price still decides
    assert f"'starts_at': '{SPIKE_OF_TWO_BLOCKS}'" in str(unlimited)
