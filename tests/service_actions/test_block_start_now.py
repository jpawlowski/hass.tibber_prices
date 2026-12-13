"""Tests for the start-now comparison and energy_kwh of the block actions."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from homeassistant.core import ServiceCall

import probatio
import pytest

from custom_components.tibber_prices.service_actions import find_cheapest_block as block_module
from custom_components.tibber_prices.service_actions.find_cheapest_block import (
    FIND_CHEAPEST_BLOCK_SERVICE_SCHEMA,
    handle_find_cheapest_block,
)
from custom_components.tibber_prices.service_actions.find_most_expensive_block import handle_find_most_expensive_block
from custom_components.tibber_prices.service_actions.helpers import ServiceTarget
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import ServiceValidationError

MIDNIGHT = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)


def _intervals(prices: list[float], start: datetime = MIDNIGHT) -> list[dict]:
    """Create quarter-hour intervals, prices in base currency."""
    return [
        {"startsAt": (start + timedelta(minutes=15 * i)).isoformat(), "total": price, "level": "NORMAL"}
        for i, price in enumerate(prices)
    ]


def _install_target(
    monkeypatch: pytest.MonkeyPatch,
    intervals: list[dict],
    *,
    now: datetime = MIDNIGHT,
) -> list[tuple[datetime, datetime]]:
    """Route the handler to a fake home and return the ranges it asks for."""
    requests: list[tuple[datetime, datetime]] = []

    async def _get_intervals(start_time: datetime, end_time: datetime, **_kwargs: object) -> tuple[list[dict], bool]:
        requests.append((start_time, end_time))
        return [iv for iv in intervals if start_time <= datetime.fromisoformat(iv["startsAt"]) < end_time], False

    entry = SimpleNamespace(
        data={"home_id": "home_1"},
        options={},
        state=ConfigEntryState.LOADED,
        runtime_data=SimpleNamespace(coordinator=SimpleNamespace(data={"currency": "EUR"})),
    )
    coordinator = SimpleNamespace(
        async_get_intervals=_get_intervals,
        time=SimpleNamespace(now=lambda: now),
        headless=False,
        data={"priceInfo": intervals},
    )
    target = ServiceTarget(entry=entry, subentry=None, coordinator=coordinator)
    monkeypatch.setattr(block_module, "resolve_service_target", lambda _hass, _entry_id, _view="": target)
    monkeypatch.setattr(block_module, "resolve_home_timezone", lambda _coord, _home_id: "UTC")
    return requests


async def _call(data: dict[str, Any], *, most_expensive: bool = False) -> dict[str, Any]:
    """Call a block action with smoothing and relaxation off unless asked."""
    handler = handle_find_most_expensive_block if most_expensive else handle_find_cheapest_block
    call = SimpleNamespace(
        hass=object(),
        data={"duration": timedelta(hours=1), "smooth_outliers": False, "allow_relaxation": False, **data},
    )
    return cast("dict[str, Any]", await handler(cast("ServiceCall", call)))


@pytest.mark.asyncio
async def test_start_now_is_compared_without_energy(monkeypatch: pytest.MonkeyPatch) -> None:
    """Difference and percentage need no consumption figure."""
    requests = _install_target(monkeypatch, _intervals([0.30] * 4 + [0.10] * 4))

    response = await _call({})

    assert response["price_comparison"]["start_now"] == {
        "start": MIDNIGHT.isoformat(),
        "price_mean": 30.0,
        "price_difference": 20.0,
        "savings_percent": 66.7,
    }
    assert "cost" not in response["window"]
    # The search range already covers "now", so nothing is fetched twice.
    assert len(requests) == 1


@pytest.mark.asyncio
async def test_energy_kwh_adds_cost_and_savings_in_base_currency(monkeypatch: pytest.MonkeyPatch) -> None:
    """Costs are in EUR even while prices are shown in cents."""
    _install_target(monkeypatch, _intervals([0.30] * 4 + [0.10] * 4))

    response = await _call({"energy_kwh": 2.0})

    assert response["price_unit"] == "ct/kWh"
    assert response["window"]["cost"] == 0.2
    assert response["price_comparison"]["start_now"]["cost"] == 0.6
    assert response["price_comparison"]["start_now"]["savings"] == 0.4
    # The 1 kW estimate keeps its meaning and its unit.
    assert response["window"]["estimated_total_cost"] == 10.0


@pytest.mark.asyncio
async def test_later_search_start_fetches_now_and_keeps_the_sign(monkeypatch: pytest.MonkeyPatch) -> None:
    """A window that costs more than starting now is reported as negative."""
    requests = _install_target(monkeypatch, _intervals([0.10] * 4 + [0.20] * 4))

    response = await _call({"search_start": MIDNIGHT + timedelta(hours=1), "energy_kwh": 1.0})

    start_now = response["price_comparison"]["start_now"]
    assert start_now["price_difference"] == -10.0
    assert start_now["savings_percent"] == -100.0
    assert start_now["savings"] == -0.1
    assert requests[-1] == (MIDNIGHT, MIDNIGHT + timedelta(hours=1))


@pytest.mark.asyncio
async def test_start_now_begins_with_the_running_quarter_hour(monkeypatch: pytest.MonkeyPatch) -> None:
    """At 00:07 the appliance would start in the 00:00 interval."""
    _install_target(
        monkeypatch,
        _intervals([0.30] * 4 + [0.10] * 4),
        now=MIDNIGHT + timedelta(minutes=7),
    )

    response = await _call({"include_current_interval": False})

    assert response["price_comparison"]["start_now"]["start"] == MIDNIGHT.isoformat()


@pytest.mark.asyncio
async def test_no_percentage_against_a_price_of_zero_or_less(monkeypatch: pytest.MonkeyPatch) -> None:
    """A percentage of a negative price would mislead."""
    _install_target(monkeypatch, _intervals([-0.05] * 4 + [-0.10] * 4))

    response = await _call({})

    assert response["price_comparison"]["start_now"]["price_difference"] == 5.0
    assert response["price_comparison"]["start_now"]["savings_percent"] is None


@pytest.mark.asyncio
async def test_start_now_is_none_without_prices_for_now(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing current prices do not fail the search."""
    _install_target(monkeypatch, _intervals([0.10] * 4, start=MIDNIGHT + timedelta(hours=1)))

    response = await _call({})

    assert response["window_found"] is True
    assert response["price_comparison"]["start_now"] is None


@pytest.mark.asyncio
async def test_power_profile_weights_the_comparison(monkeypatch: pytest.MonkeyPatch) -> None:
    """The load shape counts for both windows, and yields costs itself."""
    _install_target(monkeypatch, _intervals([0.40, 0.20, 0.10, 0.10]))

    response = await _call({"duration": timedelta(minutes=30), "power_profile": [3000, 1000]})

    start_now = response["price_comparison"]["start_now"]
    # 0.75 kWh * 0.40 + 0.25 kWh * 0.20 against 1 kWh * 0.10
    assert start_now["cost"] == 0.35
    assert response["window"]["cost"] == 0.1
    assert start_now["savings"] == 0.25
    assert start_now["price_difference"] == 25.0
    assert start_now["savings_percent"] == 71.4


@pytest.mark.asyncio
async def test_most_expensive_block_reports_the_extra_cost(monkeypatch: pytest.MonkeyPatch) -> None:
    """Both block actions use the same sign: positive means cheaper than now."""
    _install_target(monkeypatch, _intervals([0.10] * 4 + [0.30] * 4))

    response = await _call({"energy_kwh": 1.0}, most_expensive=True)

    assert response["price_comparison"]["start_now"]["savings"] == -0.2


@pytest.mark.asyncio
async def test_energy_kwh_and_power_profile_exclude_each_other(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two sources for the consumption would contradict each other."""
    _install_target(monkeypatch, _intervals([0.10] * 4))

    with pytest.raises(ServiceValidationError) as err:
        await _call({"energy_kwh": 1.0, "power_profile": [1000] * 4})

    assert err.value.translation_key == "energy_kwh_conflicts_with_power_profile"


@pytest.mark.parametrize("value", [0, -1])
def test_schema_rejects_energy_that_is_not_positive(value: float) -> None:
    """A run consumes something."""
    with pytest.raises(probatio.Invalid):
        FIND_CHEAPEST_BLOCK_SERVICE_SCHEMA({"duration": "01:00:00", "energy_kwh": value})


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["0", "-1", "nan"])
async def test_energy_from_an_entity_is_range_checked(monkeypatch: pytest.MonkeyPatch, state: str) -> None:
    """The schema cannot see the value behind an entity reference."""
    _install_target(monkeypatch, _intervals([0.10] * 4))
    hass = SimpleNamespace(states=SimpleNamespace(get=lambda _entity_id: SimpleNamespace(state=state, attributes={})))
    call = SimpleNamespace(hass=hass, data={"duration": timedelta(hours=1), "energy_kwh": "sensor.run_energy"})

    with pytest.raises(ServiceValidationError) as err:
        await handle_find_cheapest_block(cast("ServiceCall", call))

    assert err.value.translation_key == "energy_kwh_out_of_range"
