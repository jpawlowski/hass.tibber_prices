"""Days follow the home's timezone when Home Assistant runs in another (Docker's UTC default, for one)."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.coordinator.helpers import get_intervals_for_day_offsets, parse_all_timestamps
from custom_components.tibber_prices.coordinator.midnight_handler import TibberPricesMidnightHandler
from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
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
def test_without_home_timezone_home_assistants_day_applies() -> None:
    """Tibber naming no timezone: Home Assistant's clock and days, as before."""
    time = TibberPricesTimeService(reference_time=NOW)

    assert time.now().tzinfo is UTC
    assert time.get_local_midnight(0) == datetime(2026, 12, 13, tzinfo=UTC)
