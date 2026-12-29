"""
Tests for ages and time windows in the night the clocks go back.

Python subtracts, adds and compares two times of one zone by the clock on the wall, so the hour
that repeats was measured as no time at all. The cases are written in UTC: 00:00 is the first
02:00 in Berlin, 01:00 the second.
"""

from datetime import UTC, datetime, timedelta
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.const import DOMAIN
from custom_components.tibber_prices.coordinator.lifecycle import TibberPricesLifecycle
from custom_components.tibber_prices.coordinator.price_data_manager import TibberPricesPriceDataManager
from custom_components.tibber_prices.coordinator.repairs import TibberPricesRepairManager
from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
from custom_components.tibber_prices.sensor.calculators.trend import TibberPricesTrendCalculator
from custom_components.tibber_prices.sensor.core import TibberPricesSensor
from custom_components.tibber_prices.utils.log_adapter import TibberPricesLogAdapter
from custom_components.tibber_prices.utils.price_lookup import find_price_data_for_interval
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

TZ = ZoneInfo("Europe/Berlin")
MIDNIGHT = datetime(2026, 10, 24, 22, 0, tzinfo=UTC)
SECOND_0200 = datetime(2026, 10, 25, 1, 0, tzinfo=UTC)
_LOG = TibberPricesLogAdapter(logging.getLogger(__name__), "[Test]")


def _at(hour: int, minute: int = 0) -> datetime:
    """Return a UTC time of 2026-10-25 in Berlin."""
    return datetime(2026, 10, 25, hour, minute, tzinfo=UTC).astimezone(TZ)


def _time(now: datetime) -> TibberPricesTimeService:
    return TibberPricesTimeService(reference_time=now, home_timezone=TZ)


def _trend_calculator(now: datetime, prices: list[float]) -> TibberPricesTrendCalculator:
    """Create a trend calculator over the 25 hours of the day."""
    intervals = [
        {"startsAt": (MIDNIGHT + timedelta(minutes=15 * i)).astimezone(TZ), "total": price}
        for i, price in enumerate(prices)
    ]
    coordinator = SimpleNamespace(
        data={"priceInfo": intervals, "currency": "EUR"},
        time=_time(now),
        config_entry=SimpleNamespace(options={"currency_display_mode": "base"}),
        hass=None,
    )
    coordinator.get_current_interval = lambda: find_price_data_for_interval(
        coordinator.data, coordinator.time.now(), time=coordinator.time
    )
    return TibberPricesTrendCalculator(coordinator)  # type: ignore[arg-type]


def _quarters_from_second_0200(index: int) -> int:
    """Return how many quarter hours an interval of the day lies after the second 02:00."""
    return index - (SECOND_0200 - MIDNIGHT) // timedelta(minutes=15)


@pytest.mark.unit
def test_trend_is_worked_out_again_an_hour_later() -> None:
    """The trend of the first 02:05 is an hour old at the second one, not fresh."""
    prices = [0.2 if _quarters_from_second_0200(i) < 16 else 0.2 + 0.05 * (i - 28) for i in range(100)]
    calculator = _trend_calculator(_at(0, 5), prices)
    before = calculator.get_trend_change_in_minutes_value()
    assert before is not None

    calculator.coordinator.time = _time(_at(1, 5))

    assert calculator.get_trend_change_in_minutes_value() == before - 60


@pytest.mark.unit
def test_trend_is_centered_on_the_second_of_two_equal_times() -> None:
    """Prices turn at the second 02:00: they rise at the second 02:45, not at the first one."""
    prices = [0.5 + 0.05 * abs(_quarters_from_second_0200(i)) for i in range(100)]

    assert _trend_calculator(_at(1, 45), prices).get_current_trend_value() in ("rising", "strongly_rising")


@pytest.mark.unit
@pytest.mark.parametrize("now", [_at(0), _at(1)], ids=["first-0200", "second-0200"])
def test_trajectory_halves_are_real_hours(now: datetime) -> None:
    """Each half of the next four hours covers eight quarter hours that follow each other."""
    calculator = _trend_calculator(now, [float(i + 1) for i in range(100)])
    first = (now.astimezone(UTC) - MIDNIGHT) // timedelta(minutes=15) + 1

    calculator.get_price_trajectory_value(hours=4)
    attributes = calculator.get_trajectory_attributes()

    assert attributes["first_half_4h_avg"] == first + 1 + 3.5
    assert attributes["second_half_4h_avg"] == first + 1 + 8 + 3.5


@pytest.mark.unit
@pytest.mark.parametrize("sensor", ["outlook", "trajectory"])
def test_volatility_leaves_out_the_first_of_two_equal_hours(sensor: str) -> None:
    """At the second 02:00 the prices of the first one are past and must not change the thresholds."""

    def factor(first_hour: list[float]) -> float:
        prices = [0.2 + 0.001 * i for i in range(100)]
        prices[8:12] = first_hour
        calculator = _trend_calculator(_at(1), prices)
        if sensor == "outlook":
            calculator.get_price_outlook_value(hours=4)
            return calculator.get_trend_attributes()["volatility_factor"]
        calculator.get_price_trajectory_value(hours=4)
        return calculator.get_trajectory_attributes()["volatility_factor"]

    assert factor([0.1, 3.0, 0.1, 3.0]) == factor([0.2, 0.2, 0.2, 0.2])


@pytest.mark.unit
@pytest.mark.parametrize(("now", "state"), [(_at(0, 12), "fresh"), (_at(1, 12), "cached")])
def test_prices_are_fresh_for_five_minutes_only(now: datetime, state: str) -> None:
    """Prices fetched at the first 02:10 are an hour old at the second one."""
    coordinator = Mock(time=_time(now), last_exception=None, subscription_phase="active")
    lifecycle = TibberPricesLifecycle(coordinator)
    lifecycle.end_fetch(_at(0, 10), fetched=True)

    assert lifecycle.state == state


@pytest.mark.unit
async def test_pending_contract_is_checked_after_a_real_hour() -> None:
    """The hourly check for a confirmed contract also runs in the hour that repeats."""
    api = Mock(async_get_viewer_details=AsyncMock(return_value={}))
    manager = TibberPricesPriceDataManager(
        api=api,
        store=Mock(),
        log=_LOG,
        user_update_interval=timedelta(hours=1),
        time=_time(_at(1, 30)),
        home_id="home-123",
        interval_pool=Mock(),
    )
    manager._last_user_update = _at(0, 30)  # noqa: SLF001 - the previous check

    await manager.update_user_data_if_needed(_at(1, 30))

    assert api.async_get_viewer_details.await_count == 1


@pytest.mark.integration
async def test_outage_is_reported_after_two_real_hours(hass: HomeAssistant, issue_registry: ir.IssueRegistry) -> None:
    """An outage from the first 02:30 to 03:30 has lasted two hours."""
    MockConfigEntry(domain=DOMAIN, entry_id="abc").add_to_hass(hass)
    manager = TibberPricesRepairManager(hass, "abc", "Home", _LOG)

    await manager.track_api_failure(_at(0, 30))
    await manager.track_api_failure(_at(2, 15))
    assert issue_registry.async_get_issue(DOMAIN, "api_outage_abc") is None

    await manager.track_api_failure(_at(2, 30))
    assert issue_registry.async_get_issue(DOMAIN, "api_outage_abc") is not None


@pytest.mark.unit
@pytest.mark.parametrize(("now", "active"), [(_at(0, 20), True), (_at(1, 20), False)])
def test_best_price_icon_knows_that_the_period_is_over(now: datetime, active: bool) -> None:
    """A period that ends at the first 02:45 is not running at the second 02:20."""
    sensor = Mock(coordinator=Mock(time=_time(now)))
    attributes = {"start": _at(0), "end": _at(0, 45)}

    with patch("custom_components.tibber_prices.sensor.core.get_price_intervals_attributes", return_value=attributes):
        assert TibberPricesSensor._is_best_price_period_active(sensor) is active  # noqa: SLF001 - icon input
