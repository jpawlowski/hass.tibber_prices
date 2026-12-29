"""The search actions choose by real prices, or by smoothed ones when asked to, and answer with the real ones."""

from collections.abc import Callable
from datetime import datetime, timedelta
import random
from typing import Any
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.api.queries import TibberPricesQueryType
from custom_components.tibber_prices.const import DOMAIN
from custom_components.tibber_prices.service_actions.find_cheapest_block import _attempt_find_block
from custom_components.tibber_prices.service_actions.helpers import check_min_distance_from_avg
from homeassistant.core import HomeAssistant

pytestmark = [pytest.mark.integration, pytest.mark.freeze_time("2026-12-06T11:00:00+00:00")]

TOMORROW = datetime(2026, 12, 7, tzinfo=ZoneInfo("Europe/Berlin"))
SPIKE = (TOMORROW + timedelta(hours=3)).isoformat()
SPIKE_OF_TWO_BLOCKS = (TOMORROW + timedelta(hours=5)).isoformat()


def _price(starts_at: str) -> float:
    """
    A cheap block from 02:00 to 04:00 with one spike at 03:00; the extremes of the night lie before it.

    The spike is smoothed when the search range ends at 04:00.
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


async def _call_with_defaults(
    hass: HomeAssistant, entry: MockConfigEntry, action: str, data: dict[str, Any]
) -> dict[str, Any]:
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


async def _call(hass: HomeAssistant, entry: MockConfigEntry, action: str, data: dict[str, Any]) -> dict[str, Any]:
    """Call an action that smooths outliers, unless the data say otherwise."""
    return await _call_with_defaults(hass, entry, action, {"smooth_outliers": True, **data})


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


# Two quarter hours of heating, then almost nothing
HEATING_FIRST = [2000, 2000, 100, 100]


def _cheap_while_heating(starts_at: str) -> float:
    """The hour from 01:00 is cheap for its first half only: 0.119 by consumption, but 0.30 as a plain mean."""
    start = datetime.fromisoformat(starts_at)
    return {(1, 0): 0.10, (1, 15): 0.10, (1, 30): 0.50, (1, 45): 0.50}.get((start.hour, start.minute), 0.30)


def _cheap_after_heating(starts_at: str) -> float:
    """The last hour is cheap for its second half only: 0.19 as a plain mean, but 0.271 by consumption."""
    start = datetime.fromisoformat(starts_at)
    return {(3, 0): 0.28, (3, 15): 0.28, (3, 30): 0.10, (3, 45): 0.10}.get((start.hour, start.minute), 0.30)


def _mirrored(price: Callable[[str], float]) -> Callable[[str], float]:
    """Turn cheap into expensive."""
    return lambda starts_at: round(0.60 - price(starts_at), 2)


@pytest.mark.parametrize("allow_relaxation", [False, True])
@pytest.mark.parametrize(
    ("prices_with_two_blocks", "action"),
    [
        pytest.param(_cheap_while_heating, "find_cheapest_block", id="cheapest"),
        pytest.param(_mirrored(_cheap_while_heating), "find_most_expensive_block", id="most expensive"),
    ],
    indirect=["prices_with_two_blocks"],
)
async def test_distance_with_a_power_profile_counts_by_consumption(
    hass: HomeAssistant,
    prices_with_two_blocks: None,
    init_integration: MockConfigEntry,
    action: str,
    allow_relaxation: bool,
) -> None:
    """The block that is cheap while the appliance heats keeps the distance, although its plain mean does not."""
    data = {"duration": {"hours": 1}, "power_profile": HEATING_FIRST, "min_distance_from_avg": 20}
    response = await _call(hass, init_integration, action, {**data, "allow_relaxation": allow_relaxation})

    assert response["window_found"] is True
    assert response["relaxation_applied"] is False
    window = response["window"]
    assert window["start"] == (TOMORROW + timedelta(hours=1)).isoformat()
    # What the distance is measured by can be calculated from the answer
    by_consumption = window["estimated_total_cost"] / window["estimated_load_kwh"]
    assert window["price_mean"] == pytest.approx(30)
    assert abs(by_consumption - 30) > 30 * 0.2


@pytest.mark.parametrize(
    ("prices_with_two_blocks", "action", "reason"),
    [
        pytest.param(_cheap_after_heating, "find_cheapest_block", "window_above_distance_threshold", id="cheapest"),
        pytest.param(
            _mirrored(_cheap_after_heating),
            "find_most_expensive_block",
            "window_below_distance_threshold",
            id="most expensive",
        ),
    ],
    indirect=["prices_with_two_blocks"],
)
async def test_distance_with_a_power_profile_is_not_met_by_the_plain_mean(
    hass: HomeAssistant, prices_with_two_blocks: None, init_integration: MockConfigEntry, action: str, reason: str
) -> None:
    """A block that is cheap only when the appliance needs next to nothing saves next to nothing."""
    data = {"duration": {"hours": 1}, "min_distance_from_avg": 10, "allow_relaxation": False}

    weighted = await _call(hass, init_integration, action, {**data, "power_profile": HEATING_FIRST})
    plain = await _call(hass, init_integration, action, data)

    assert weighted["window_found"] is False
    assert weighted["reason"] == reason
    assert plain["window_found"] is True


@pytest.mark.parametrize("prices_with_two_blocks", [_cheap_while_heating], indirect=True)
@pytest.mark.parametrize(("distance", "found"), [(30, True), (35, False)])
async def test_distance_of_hours_counts_the_plain_mean_with_a_power_profile(
    hass: HomeAssistant, prices_with_two_blocks: None, init_integration: MockConfigEntry, distance: int, found: bool
) -> None:
    """Hours are chosen by their plain price, a third below the average here, and the profile changes nothing."""
    data = {"duration": {"hours": 1}, "min_distance_from_avg": distance, "allow_relaxation": False}

    with_profile = await _call(hass, init_integration, "find_cheapest_hours", {**data, "power_profile": HEATING_FIRST})
    without = await _call(hass, init_integration, "find_cheapest_hours", data)

    assert with_profile["intervals_found"] is found
    assert without["intervals_found"] is found


@pytest.mark.parametrize("with_profile", [False, True])
def test_block_is_found_exactly_when_one_keeps_the_distance(with_profile: bool) -> None:
    """Compare with every window of small random ranges, with and without smoothing, in both directions."""
    rng = random.Random(20261229)
    found = 0
    for _ in range(1500):
        prices = [rng.choice([-0.05, 0.1, 0.2, 0.21, 0.22, 0.35, 0.4]) for _ in range(rng.randint(8, 11))]
        if rng.random() < 0.5:
            prices = [0.2, 0.202, 0.198, 0.201, 0.2, 0.202, 0.198, 0.201, 0.35, 0.2, 0.199, 0.201]
        intervals = [
            {"startsAt": (TOMORROW + timedelta(minutes=15 * index)).isoformat(), "total": price, "level": "NORMAL"}
            for index, price in enumerate(prices)
        ]
        count, distance, reverse = rng.randint(2, 4), round(rng.uniform(1, 45), 1), rng.random() < 0.5
        profile = [rng.choice([100, 800, 2000]) for _ in range(count)]
        weights = profile if with_profile else [1] * count
        means = [
            sum(price * weight for price, weight in zip(prices[first : first + count], weights, strict=True))
            / sum(weights)
            for first in range(len(prices) - count + 1)
        ]
        average = sum(prices) / len(prices)

        result, _ = _attempt_find_block(
            intervals,
            max_price_level=None,
            min_price_level=None,
            duration_intervals=count,
            smooth_outliers=rng.random() < 0.5,
            min_distance_from_avg=distance,
            power_profile=profile if with_profile else None,
            reverse=reverse,
        )

        keeps = [check_min_distance_from_avg(mean, average, distance, reverse=reverse) for mean in means]
        assert (result is not None) == any(keeps), (prices, profile, distance, reverse)
        found += result is not None
    assert 300 < found < 1200


def _night_with(outlier: float, lowest: float) -> Callable[[str], float]:
    """A flat night with an outlier at 05:00, beside the lowest price at 00:30, which is never smoothed."""

    def price(starts_at: str) -> float:
        start = datetime.fromisoformat(starts_at)
        return {(0, 30): lowest, (2, 0): 0.45, (5, 0): outlier}.get((start.hour, start.minute), 0.30)

    return price


OUTLIERS = [
    pytest.param(_two_blocks, id="spike"),
    pytest.param(_night_with(0.15, 0.10), id="dip"),
    pytest.param(_night_with(-0.05, -0.10), id="negative price"),
]


def _reported_prices(response: dict[str, Any]) -> list[float]:
    """Return the prices of all intervals the action chose, in ct."""
    charging = (response.get("charging") or {}).get("schedule")
    parts = [response.get("window"), *(response.get("tasks") or [])]
    for schedule in (response.get("schedule"), charging):
        parts += schedule["segments"] if schedule else []
    return [interval["price"] for part in parts if part for interval in part["intervals"]]


@pytest.mark.parametrize("prices_with_two_blocks", OUTLIERS, indirect=True)
@pytest.mark.parametrize("hours", [0.5, 1, 2])
async def test_default_finds_the_truly_cheapest_selection(
    hass: HomeAssistant,
    prices_with_two_blocks: None,
    init_integration: MockConfigEntry,
    request: pytest.FixtureRequest,
    hours: float,
) -> None:
    """Without smooth_outliers no window and no pick of quarter hours costs less than the one returned."""
    price = request.node.callspec.params["prices_with_two_blocks"]
    night = [price((TOMORROW + timedelta(minutes=15 * index)).isoformat()) * 100 for index in range(24)]
    count = int(hours * 4)
    windows = [sum(night[first : first + count]) for first in range(len(night) - count + 1)]
    duration = {"duration": {"minutes": 15 * count}}
    end = {"search_end": TOMORROW + timedelta(hours=6)}
    battery = {"current_soc_kwh": 0, "target_soc_kwh": count, "max_charge_power_w": 4000}

    async def total(action: str, data: dict[str, Any]) -> float:
        prices = _reported_prices(await _call_with_defaults(hass, init_integration, action, {**end, **data}))
        assert len(prices) == count
        return sum(prices)

    assert await total("find_cheapest_block", duration) == pytest.approx(min(windows))
    assert await total("find_most_expensive_block", duration) == pytest.approx(max(windows))
    assert await total("find_cheapest_schedule", {"tasks": [{"name": "a", **duration}]}) == pytest.approx(min(windows))
    assert await total("find_cheapest_hours", duration) == pytest.approx(sum(sorted(night)[:count]))
    assert await total("find_most_expensive_hours", duration) == pytest.approx(sum(sorted(night)[-count:]))
    assert await total("plan_charging", battery) == pytest.approx(sum(sorted(night)[:count]))


@pytest.mark.parametrize("prices_with_two_blocks", [_night_with(-0.05, -0.10)], indirect=True)
@pytest.mark.parametrize(
    ("action", "data"),
    [
        ("find_cheapest_hours", {"duration": {"minutes": 30}}),
        ("plan_charging", {"current_soc_kwh": 0, "target_soc_kwh": 2, "max_charge_power_w": 4000}),
    ],
)
async def test_smoothing_on_request_leaves_out_the_outlier(
    hass: HomeAssistant,
    prices_with_two_blocks: None,
    init_integration: MockConfigEntry,
    action: str,
    data: dict[str, Any],
) -> None:
    """With smooth_outliers the odd quarter hour does not decide, even where it is the cheaper choice."""
    night = {"search_end": TOMORROW + timedelta(hours=6)}

    by_default = _reported_prices(await _call_with_defaults(hass, init_integration, action, {**data, **night}))
    smoothed = _reported_prices(await _call(hass, init_integration, action, {**data, **night}))

    assert sorted(by_default) == pytest.approx([-10, -5])
    assert sorted(smoothed) == pytest.approx([-10, 30])
