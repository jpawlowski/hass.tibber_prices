"""Days follow the home's timezone when Home Assistant runs in another (Docker's UTC default, for one)."""

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.coordinator.core import TibberPricesDataUpdateCoordinator
from custom_components.tibber_prices.coordinator.helpers import get_intervals_for_day_offsets, parse_all_timestamps
from custom_components.tibber_prices.coordinator.midnight_handler import TibberPricesMidnightHandler
from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
from custom_components.tibber_prices.sensor.attributes.interval import _add_outlook_attributes
from custom_components.tibber_prices.time_travel import MODE_DAYS, TimeShift
from custom_components.tibber_prices.utils.average import calculate_next_n_hours_mean
from custom_components.tibber_prices.utils.price import find_price_data_for_interval
from homeassistant.util import dt as dt_util

BERLIN = ZoneInfo("Europe/Berlin")
# 00:15 in Berlin on 14 December, still 13 December on Home Assistant's UTC clock
NOW = datetime(2026, 12, 13, 23, 15, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _home_assistant_on_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dt_util, "DEFAULT_TIME_ZONE", UTC)


def _berlin_days(first: datetime, days: int) -> list[dict]:
    """Quarter hours of whole Berlin days, with UTC start times as they may come from a cache."""
    start = first.astimezone(UTC)
    end = (first + timedelta(days=days)).astimezone(UTC)
    count = int((end - start) / timedelta(minutes=15))
    return [{"startsAt": start + timedelta(minutes=15 * i), "total": 0.1} for i in range(count)]


@pytest.mark.unit
def test_clock_works_in_the_homes_timezone() -> None:
    """Now, midnight and interval times are the home's; the day has turned over at the home's midnight."""
    time = TibberPricesTimeService(reference_time=NOW, home_timezone=BERLIN)

    assert time.now() == NOW
    assert time.now().tzinfo is BERLIN
    assert time.get_local_midnight(0) == datetime(2026, 12, 14, tzinfo=BERLIN)
    assert time.get_day_boundaries("yesterday") == (
        datetime(2026, 12, 13, tzinfo=BERLIN),
        datetime(2026, 12, 14, tzinfo=BERLIN),
    )
    assert time.start_of_local_day() == datetime(2026, 12, 14, tzinfo=BERLIN)


@pytest.mark.unit
def test_interval_times_are_brought_into_the_homes_timezone() -> None:
    """API strings and cached datetimes alike, so a stored start's date is the home's."""
    time = TibberPricesTimeService(reference_time=NOW, home_timezone=BERLIN)
    data = {
        "price_info": [
            {"startsAt": "2026-12-13T23:00:00+00:00"},
            {"startsAt": datetime(2026, 12, 13, 23, 15, tzinfo=UTC)},
        ]
    }

    parse_all_timestamps(data, time=time)

    starts = [interval["startsAt"] for interval in data["price_info"]]
    assert [(start.tzinfo, start.hour, start.minute) for start in starts] == [(BERLIN, 0, 0), (BERLIN, 0, 15)]


@pytest.mark.unit
def test_day_offsets_cut_whole_home_days() -> None:
    """Today, yesterday and tomorrow are whole Berlin days, not UTC days sliced an hour off."""
    time = TibberPricesTimeService(reference_time=NOW, home_timezone=BERLIN)
    data = {"priceInfo": _berlin_days(datetime(2026, 12, 12, tzinfo=BERLIN), 4), "referenceTime": time.now()}

    for offset, day in ((-1, 13), (0, 14), (1, 15)):
        intervals = get_intervals_for_day_offsets(data, [offset])
        starts = [interval["startsAt"] for interval in intervals]
        assert len(starts) == 96
        assert min(starts) == datetime(2026, 12, day, tzinfo=BERLIN)


@pytest.mark.unit
def test_turnover_follows_the_homes_midnight() -> None:
    """Berlin's midnight turns the day over while Home Assistant's UTC date stays; a check stored in UTC counts by Berlin's date."""
    handler = TibberPricesMidnightHandler()
    handler.update_check_time(datetime(2026, 12, 13, 22, 50, tzinfo=UTC))  # 23:50 in Berlin

    assert handler.is_turnover_needed(TibberPricesTimeService(reference_time=NOW, home_timezone=BERLIN).now())

    handler.mark_turnover_done(datetime(2026, 12, 13, 23, 5, tzinfo=UTC))  # 00:05 in Berlin, stored in UTC
    assert not handler.is_turnover_needed(TibberPricesTimeService(reference_time=NOW, home_timezone=BERLIN).now())


@pytest.mark.unit
def test_outlook_names_the_homes_time_zone_and_yesterdays_span() -> None:
    """Cards cut days and show times on the home's clock: the outlook gives them its zone and yesterday's span."""
    time = TibberPricesTimeService(reference_time=NOW, home_timezone=BERLIN)
    data = {"priceInfo": _berlin_days(datetime(2026, 12, 12, tzinfo=BERLIN), 3), "referenceTime": time.now()}
    attributes: dict = {}

    _add_outlook_attributes(attributes, Mock(data=data), time=time, config_entry=Mock(options={}))

    assert attributes["home_time_zone"] == "Europe/Berlin"
    yesterday = attributes["outlook_yesterday"]
    assert (yesterday["date"], yesterday["start"], yesterday["end"]) == (
        "2026-12-13",
        "2026-12-13T00:00:00+01:00",
        "2026-12-14T00:00:00+01:00",
    )


@pytest.mark.unit
def test_time_travel_shifts_the_homes_wall_clock() -> None:
    """100 days back from 00:30 Berlin summer time is 00:30 Berlin winter time, not the UTC hour before midnight."""
    coordinator = Mock(spec=TibberPricesDataUpdateCoordinator)
    coordinator._time_shift = TimeShift(mode=MODE_DAYS, days=-100)  # noqa: SLF001
    coordinator._home_timezone_of = Mock(return_value=BERLIN)  # noqa: SLF001
    coordinator._home_id = "home"  # noqa: SLF001
    real_now = datetime(2026, 7, 1, 22, 30, tzinfo=UTC)  # 00:30 on 2 July in Berlin

    with (
        patch("custom_components.tibber_prices.coordinator.core.dt_util.now", return_value=real_now),
        patch("custom_components.tibber_prices.coordinator.core.find_subscription", return_value=None),
    ):
        time = TibberPricesDataUpdateCoordinator._time_service_for(coordinator, {"viewer": {}})  # noqa: SLF001

    assert time.now() == datetime(2026, 3, 24, 0, 30, tzinfo=BERLIN)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("now", "starts_at"),
    [
        pytest.param(datetime(2026, 10, 25, 0, 15, tzinfo=UTC), "2026-10-25T00:15:00+00:00", id="first-02-15"),
        pytest.param(datetime(2026, 10, 25, 1, 15, tzinfo=UTC), "2026-10-25T01:15:00+00:00", id="repeated-02-15"),
    ],
)
def test_current_interval_is_found_in_the_repeated_hour(now: datetime, starts_at: str) -> None:
    """When Berlin's clocks go back, 02:15 comes twice; each finds its own quarter hour, not the first."""
    time = TibberPricesTimeService(reference_time=now, home_timezone=BERLIN)
    data = {"priceInfo": _berlin_days(datetime(2026, 10, 24, tzinfo=BERLIN), 2), "referenceTime": time.now()}
    for interval in data["priceInfo"]:
        interval["startsAt"] = time.as_local(interval["startsAt"])

    found = find_price_data_for_interval(data, time.now(), time=time)

    assert found is not None
    assert found["startsAt"].astimezone(UTC).isoformat() == starts_at
    assert time.is_current_interval(found["startsAt"], time.get_next_interval_start())
    assert time.get_next_interval_start().astimezone(UTC) == found["startsAt"].astimezone(UTC) + timedelta(minutes=15)
    assert time.get_interval_end(found["startsAt"]) == time.get_next_interval_start()


@pytest.mark.unit
def test_next_hours_start_after_the_repeated_quarter_hour() -> None:
    """At the second 02:15 in Berlin, the next hour's average begins at the second 02:30."""
    time = TibberPricesTimeService(reference_time=datetime(2026, 10, 25, 1, 15, tzinfo=UTC), home_timezone=BERLIN)
    intervals = _berlin_days(datetime(2026, 10, 24, tzinfo=BERLIN), 2)
    for index, interval in enumerate(intervals):
        interval["startsAt"] = time.as_local(interval["startsAt"])
        interval["total"] = float(index)
    data = {"priceInfo": intervals, "referenceTime": time.now()}
    second_0230 = next(
        i
        for i, x in enumerate(intervals)
        if x["startsAt"].astimezone(UTC) == time.get_next_interval_start().astimezone(UTC)
    )

    mean, _ = calculate_next_n_hours_mean(data, 1, time=time)

    assert mean == sum(range(second_0230, second_0230 + 4)) / 4


@pytest.mark.unit
def test_without_home_timezone_home_assistants_day_applies() -> None:
    """Tibber naming no timezone: Home Assistant's clock and days, as before."""
    time = TibberPricesTimeService(reference_time=NOW)

    assert time.now().tzinfo is UTC
    assert time.get_local_midnight(0) == datetime(2026, 12, 13, tzinfo=UTC)
