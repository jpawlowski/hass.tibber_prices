"""
Tests for the one answer to "are tomorrow's prices there?".

Tomorrow counts as available only once every quarter hour of the day Tibber
publishes is there - 92, 96 or 100 of them, depending on DST - counted in the
home's timezone, which Home Assistant's may differ from. Everything that decides on it
(the binary sensor, the fetch, the lifecycle, the repair, the chart window)
asks `get_tomorrow_status()`.
"""

from datetime import date, datetime, timedelta
import logging
from typing import Any
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.coordinator.core import TibberPricesDataUpdateCoordinator
from custom_components.tibber_prices.coordinator.helpers import get_intervals_for_day_offsets, get_tomorrow_status
from custom_components.tibber_prices.coordinator.price_data_manager import TibberPricesPriceDataManager
from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
from custom_components.tibber_prices.utils import chart_data
from custom_components.tibber_prices.utils.log_adapter import TibberPricesLogAdapter

_LOG = TibberPricesLogAdapter(logging.getLogger(__name__), "[Test]")


def _day(day: date, zone: ZoneInfo, *, count: int | None = None) -> list[dict[str, Any]]:
    """Return the quarter hours of a local day (DST-aware), or only its first `count`."""
    start = datetime(day.year, day.month, day.day, tzinfo=zone)
    following = day + timedelta(days=1)
    end = datetime(following.year, following.month, following.day, tzinfo=zone)
    intervals: list[dict[str, Any]] = []
    moment = start.astimezone(ZoneInfo("UTC"))
    while moment < end:
        intervals.append({"startsAt": moment.astimezone(zone), "total": 0.25})
        moment += timedelta(minutes=15)
    return intervals[:count] if count is not None else intervals


def _time(reference: datetime, offset: timedelta | None = None) -> TibberPricesTimeService:
    return TibberPricesTimeService(reference, offset=offset)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("tomorrow_count", "expected"),
    [
        pytest.param(0, "none", id="none"),
        pytest.param(1, "partial", id="one-interval"),
        pytest.param(95, "partial", id="one-short"),
        pytest.param(None, "full", id="whole-day"),
    ],
)
def test_status_counts_tomorrows_intervals(berlin: ZoneInfo, tomorrow_count: int | None, expected: str) -> None:
    """Tomorrow is full only with all 96 quarter hours of an ordinary day."""
    today = date(2026, 6, 10)
    data = {"priceInfo": _day(today, berlin) + _day(date(2026, 6, 11), berlin, count=tomorrow_count)}

    status = get_tomorrow_status(data, time=_time(datetime(2026, 6, 10, 14, 0, tzinfo=berlin)))

    assert status == expected


@pytest.mark.unit
def test_status_without_data_is_none(berlin: ZoneInfo) -> None:
    """No coordinator data at all means no tomorrow."""
    assert get_tomorrow_status(None, time=_time(datetime(2026, 6, 10, 14, 0, tzinfo=berlin))) == "none"


@pytest.mark.unit
@pytest.mark.parametrize(
    ("tomorrow", "length", "expected"),
    [
        pytest.param(date(2026, 3, 29), 92, "full", id="spring-forward-92"),
        pytest.param(date(2026, 10, 25), 100, "full", id="fall-back-100"),
        pytest.param(date(2026, 10, 25), 96, "partial", id="fall-back-96-is-partial"),
    ],
)
def test_status_follows_dst(berlin: ZoneInfo, tomorrow: date, length: int, expected: str) -> None:
    """A DST day is complete with the quarter hours it really has."""
    data = {"priceInfo": _day(tomorrow, berlin, count=length)}
    reference = datetime(tomorrow.year, tomorrow.month, tomorrow.day, 14, 0, tzinfo=berlin) - timedelta(days=1)

    status = get_tomorrow_status(data, time=_time(reference))

    assert status == expected


@pytest.mark.unit
@pytest.mark.parametrize(
    ("home_timezone", "hour", "tomorrow_count", "expected"),
    [
        pytest.param("Europe/Berlin", 18, None, "full", id="home-day-complete"),
        pytest.param("Europe/Berlin", 18, 95, "partial", id="home-day-one-short"),
        # 00:30 in Berlin: the home's day has turned over, its tomorrow is 9 December
        pytest.param("Europe/Berlin", 23, None, "none", id="home-already-past-midnight"),
        pytest.param(None, 18, None, "partial", id="without-home-timezone-ha-day"),
    ],
)
def test_status_follows_the_homes_day_when_home_assistant_runs_in_utc(
    berlin: ZoneInfo, home_timezone: str | None, hour: int, tomorrow_count: int | None, expected: str
) -> None:
    """Tibber's Berlin day ends at 23:00 UTC: Home Assistant on UTC still sees a whole day, and days turn over at the home's midnight."""
    utc = ZoneInfo("UTC")
    data = {"priceInfo": _day(date(2026, 12, 7), berlin) + _day(date(2026, 12, 8), berlin, count=tomorrow_count)}
    time = TibberPricesTimeService(
        datetime(2026, 12, 7, hour, 30, tzinfo=utc), home_timezone=ZoneInfo(home_timezone) if home_timezone else None
    )

    assert get_tomorrow_status(data, time=time) == expected


@pytest.mark.unit
def test_status_follows_a_time_travel_clock(berlin: ZoneInfo) -> None:
    """A view a week back checks its own tomorrow, not the real one."""
    real_now = datetime(2026, 6, 17, 14, 0, tzinfo=berlin)
    view = _time(real_now, offset=timedelta(days=-7))
    data = {"priceInfo": _day(date(2026, 6, 10), berlin) + _day(date(2026, 6, 11), berlin)}

    assert get_tomorrow_status(data, time=view) == "full"
    assert get_tomorrow_status(data, time=_time(real_now)) == "none"


def _manager(time: TibberPricesTimeService) -> TibberPricesPriceDataManager:
    return TibberPricesPriceDataManager(
        api=Mock(),
        store=Mock(),
        log=_LOG,
        user_update_interval=timedelta(days=1),
        time=time,
        home_id="home-123",
        interval_pool=Mock(),
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    ("tomorrow_count", "fetch"),
    [
        pytest.param(0, True, id="none"),
        pytest.param(48, True, id="partial-keeps-fetching"),
        pytest.param(None, False, id="full-stops"),
    ],
)
def test_partial_tomorrow_keeps_fetching(berlin: ZoneInfo, tomorrow_count: int | None, *, fetch: bool) -> None:
    """Regression: half of tomorrow used to count as there and stopped the fetch for the day."""
    data = _day(date(2026, 6, 10), berlin) + _day(date(2026, 6, 11), berlin, count=tomorrow_count)
    manager = _manager(_time(datetime(2026, 6, 10, 14, 0, tzinfo=berlin)))

    assert manager.should_fetch_tomorrow_data(data) is fetch


@pytest.mark.unit
@pytest.mark.parametrize(
    ("tomorrow_count", "offsets"),
    [
        pytest.param(48, [-1, 0], id="partial-yesterday-today"),
        pytest.param(None, [0, 1], id="full-today-tomorrow"),
    ],
)
def test_chart_rolling_window_waits_for_a_complete_tomorrow(
    berlin: ZoneInfo, tomorrow_count: int | None, offsets: list[int]
) -> None:
    """The default get_chartdata window moves to today and tomorrow only once tomorrow is whole."""
    reference = datetime(2026, 6, 10, 14, 0, tzinfo=berlin)
    coordinator = Mock()
    coordinator.time = _time(reference)
    coordinator.data = {
        "referenceTime": reference,
        "priceInfo": _day(date(2026, 6, 9), berlin)
        + _day(date(2026, 6, 10), berlin)
        + _day(date(2026, 6, 11), berlin, count=tomorrow_count),
    }

    with patch.object(chart_data, "get_intervals_for_day_offsets", wraps=get_intervals_for_day_offsets) as spy:
        chart_data.build_chartdata_response(coordinator, {"metadata": "only"})

    assert spy.call_args_list[0].args[1] == offsets


@pytest.mark.unit
def test_chart_day_tomorrow_returns_a_partial_day(berlin: ZoneInfo) -> None:
    """Asking for tomorrow explicitly still returns the part of it that is there."""
    reference = datetime(2026, 6, 10, 14, 0, tzinfo=berlin)
    coordinator = Mock()
    coordinator.time = _time(reference)
    coordinator.data = {
        "referenceTime": reference,
        "priceInfo": _day(date(2026, 6, 10), berlin) + _day(date(2026, 6, 11), berlin, count=48),
    }

    returned: list[list[dict[str, Any]]] = []

    def record(*args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        returned.append(get_intervals_for_day_offsets(*args, **kwargs))
        return returned[-1]

    with patch.object(chart_data, "get_intervals_for_day_offsets", side_effect=record):
        chart_data.build_chartdata_response(coordinator, {"day": "tomorrow", "metadata": "only"})

    assert len(returned[0]) == 48


@pytest.mark.unit
def test_coordinator_clock_carries_the_homes_timezone_from_user_data() -> None:
    """The coordinator hands the home's timezone from Tibber's user data to every clock it creates."""
    coordinator = Mock(spec=TibberPricesDataUpdateCoordinator)
    coordinator._time_shift = Mock(resolve=Mock(return_value=None))  # noqa: SLF001
    coordinator._home_id = "home"  # noqa: SLF001
    coordinator._home_timezone = None  # noqa: SLF001
    coordinator._home_timezone_source = None  # noqa: SLF001
    coordinator._home_timezone_of = TibberPricesDataUpdateCoordinator._home_timezone_of.__get__(coordinator)  # noqa: SLF001
    user_data = {"viewer": {"homes": [{"id": "home", "timeZone": "Europe/Berlin"}]}}
    utc = ZoneInfo("UTC")

    with patch(
        "custom_components.tibber_prices.coordinator.core.dt_util.now",
        return_value=datetime(2026, 12, 7, 18, 30, tzinfo=utc),
    ):
        time = TibberPricesDataUpdateCoordinator._time_service_for(coordinator, user_data)  # noqa: SLF001

    assert time.get_home_day_boundaries(1)[0] == datetime(2026, 12, 8, tzinfo=ZoneInfo("Europe/Berlin"))
