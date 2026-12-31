"""Long ranges come back complete from the interval pool, whatever its cache limit and the API's answers."""

import asyncio
import base64
from bisect import bisect_left
from datetime import UTC, datetime, timedelta
from functools import partial
import random
import re
import threading
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.api.client import TibberPricesApiClient
from custom_components.tibber_prices.api.exceptions import TibberPricesApiClientCommunicationError
from custom_components.tibber_prices.api.queries import TibberPricesQueryType
from custom_components.tibber_prices.const import DOMAIN
from custom_components.tibber_prices.coordinator.interval_pool.garbage_collector import MAX_CACHE_SIZE
from custom_components.tibber_prices.coordinator.interval_pool.manager import TibberPricesIntervalPool
from custom_components.tibber_prices.coordinator.interval_pool.routing import get_price_intervals_for_range
from custom_components.tibber_prices.logic import price_window
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

BERLIN = ZoneInfo("Europe/Berlin")
HOME_ID = "home-1"
USER_DATA: dict[str, Any] = {"viewer": {"homes": [{"id": HOME_ID, "timeZone": "Europe/Berlin"}]}}
NOW = "2026-12-06T11:00:00+00:00"
# Before this moment Tibber's prices changed once an hour, and the four quarter hours of an hour cost the same
PRICES_PER_QUARTER_HOUR_SINCE = datetime(2025, 10, 1, tzinfo=BERLIN)
SENSOR_DAYS = 4 * 96
# The most intervals Tibber sends in one answer, whatever a query asks for
PAGE_SIZE = 672


def _day(value: str) -> datetime:
    """Return midnight in Berlin of an ISO date."""
    return datetime.fromisoformat(value).replace(tzinfo=BERLIN)


class SimulatedTibber:
    """
    Tibber's price history below the real client, as measured on the real API in December 2026.

    An answer holds at most PAGE_SIZE intervals. ``after`` is rounded down to the full hour and inclusive, so a
    page that continues at the end cursor of the one before repeats up to four intervals.
    """

    def __init__(self, first: str = "2025-07-01", end: str = "2026-12-08") -> None:
        """Create prices for every interval from ``first`` up to midnight of ``end``."""
        self._starts: list[datetime] = []
        self.nodes: list[dict[str, Any]] = []
        self.range_calls = 0
        self.recent_calls = 0
        self.fail_on_range_call: int | None = None
        self.extra_intervals = 0
        self.repeat_first_page = False
        self.viewer: dict[str, Any] = {}
        start, last = _day(first).astimezone(UTC), _day(end).astimezone(UTC)
        total = 0.0
        while start < last:
            if start >= PRICES_PER_QUARTER_HOUR_SINCE or start.minute == 0:
                total = round(0.2 + len(self.nodes) % 97 / 1000, 4)
            self._starts.append(start)
            self.nodes.append(
                {
                    "startsAt": start.astimezone(BERLIN).isoformat(),
                    "total": total,
                    "energy": 0.1,
                    "tax": 0.1,
                    "level": "NORMAL",
                }
            )
            start += timedelta(minutes=15)

    def between(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        """Return the intervals starting in [start, end)."""
        return self.nodes[self._position(start) : self._position(end)]

    def remove(self, start: datetime, end: datetime) -> None:
        """Forget the prices of [start, end), as if Tibber did not have them."""
        first, after = self._position(start), self._position(end)
        self._starts = self._starts[:first] + self._starts[after:]
        self.nodes = self.nodes[:first] + self.nodes[after:]

    def _position(self, moment: datetime) -> int:
        return bisect_left(self._starts, moment.astimezone(UTC))

    async def answer(
        self,
        _client: TibberPricesApiClient,
        data: dict | None = None,
        _headers: dict | None = None,
        query_type: TibberPricesQueryType = TibberPricesQueryType.USER,
    ) -> dict[str, Any]:
        """Answer a query the way ``TibberPricesApiClient._api_wrapper`` returns it."""
        await asyncio.sleep(0)
        if query_type is TibberPricesQueryType.USER:
            return {"viewer": self.viewer}
        assert data is not None
        match = re.search(r'priceInfoRange\(resolution:QUARTER_HOURLY, first:(\d+), after: "([^"]+)"\)', data["query"])
        assert match is not None
        cursor = datetime.fromisoformat(base64.b64decode(match[2]).decode())
        first = self._position(cursor.replace(minute=0, second=0, microsecond=0))
        subscription: dict[str, Any] = {}
        if query_type is TibberPricesQueryType.PRICE_INFO_RANGE:
            self.range_calls += 1
            if self.range_calls == self.fail_on_range_call:
                msg = "Connection lost"
                raise TibberPricesApiClientCommunicationError(msg)
            if self.repeat_first_page:
                first = self._first_page = getattr(self, "_first_page", first)
            wanted = int(match[1]) + self.extra_intervals
            nodes = self.nodes[first : first + min(wanted, PAGE_SIZE)]
        else:
            self.recent_calls += 1
            nodes = self.nodes[first : first + min(int(match[1]), PAGE_SIZE)]
            today = dt_util.now(BERLIN).replace(hour=0, minute=0, second=0, microsecond=0)
            subscription["priceInfo"] = {
                "today": self.between(today, today + timedelta(days=1)),
                "tomorrow": self.between(today + timedelta(days=1), today + timedelta(days=2)),
            }
        subscription["priceInfoRange"] = {
            "pageInfo": {
                "count": len(nodes),
                "hasNextPage": first + len(nodes) < len(self.nodes),
                "endCursor": base64.b64encode(nodes[-1]["startsAt"].encode()).decode() if nodes else None,
            },
            "edges": [{"node": dict(node)} for node in nodes],
        }
        return {"viewer": {"home": {"id": HOME_ID, "currentSubscription": subscription}}}


@pytest.fixture(scope="module")
def history() -> SimulatedTibber:
    """The price history, built once; ``tibber`` hands each test its own counters."""
    return SimulatedTibber()


@pytest.fixture
def tibber(history: SimulatedTibber, mock_api: AsyncMock, tibber_viewer: dict[str, Any]) -> SimulatedTibber:
    """Answer every query of the real client from the simulated history."""
    simulated = object.__new__(SimulatedTibber)
    vars(simulated).update(vars(history))
    simulated.viewer = tibber_viewer
    mock_api.side_effect = simulated.answer
    return simulated


@pytest.fixture
def pool(tibber: SimulatedTibber) -> TibberPricesIntervalPool:
    """An empty live pool of a home in Berlin."""
    return _pool()


def _pool() -> TibberPricesIntervalPool:
    client = TibberPricesApiClient("test-access-token", MagicMock(), "test", dt_util.now)
    pool = TibberPricesIntervalPool(home_id=HOME_ID, api=client)
    pool.set_user_data_source(lambda: USER_DATA)
    return pool


def _starts(intervals: list[dict[str, Any]]) -> list[str]:
    return [interval["startsAt"] for interval in intervals]


def _assert_complete(intervals: list[dict[str, Any]], expected: list[dict[str, Any]]) -> None:
    """Check that ``intervals`` holds every expected interval exactly once, in order."""
    got, wanted = _starts(intervals), _starts(expected)
    missing, surplus = set(wanted) - set(got), set(got) - set(wanted)
    assert (len(got), len(missing), len(surplus)) == (len(wanted), 0, 0), (
        f"{len(got)} of {len(wanted)} intervals, {len(missing)} missing from {min(missing, default=None)} "
        f"to {max(missing, default=None)}, {len(surplus)} surplus"
    )
    assert got == wanted, "intervals are not in chronological order"
    assert intervals == expected


def _cached_total(pool: TibberPricesIntervalPool) -> int:
    return sum(len(group["intervals"]) for group in pool.to_dict()["fetch_groups"])


async def _request(pool: TibberPricesIntervalPool, start: datetime, end: datetime) -> list[dict[str, Any]]:
    """Ask the pool as a service action does."""
    intervals, _ = await pool.get_intervals(start, end, track_degraded=False)
    return intervals


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
@pytest.mark.parametrize("days", [11, 60, 480])
async def test_long_request_is_complete_beside_the_cached_sensor_days(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber, days: int
) -> None:
    """A request longer than the cache limit is answered in full; the sensor days stay, the rest is evicted."""
    await pool.get_sensor_data()
    end = _day("2026-12-08")
    start = end - timedelta(days=days)

    intervals = await _request(pool, start, end)

    _assert_complete(intervals, tibber.between(start, end))
    assert _cached_total(pool) <= MAX_CACHE_SIZE
    calls = tibber.range_calls + tibber.recent_calls
    sensor_days, api_called = await pool.get_sensor_data()
    assert len(sensor_days) == SENSOR_DAYS
    assert api_called is False
    assert tibber.range_calls + tibber.recent_calls == calls


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
async def test_long_request_into_an_empty_pool_keeps_the_cache_limit(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber
) -> None:
    """History fetched together with the sensor days does not stay in the cache with them."""
    start, end = _day("2026-11-08"), _day("2026-12-08")

    intervals = await _request(pool, start, end)

    _assert_complete(intervals, tibber.between(start, end))
    assert _cached_total(pool) <= MAX_CACHE_SIZE


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
async def test_second_identical_request_is_complete(pool: TibberPricesIntervalPool, tibber: SimulatedTibber) -> None:
    """Repeating a long request returns the same intervals."""
    await pool.get_sensor_data()
    start, end = _day("2026-11-08"), _day("2026-12-08")

    first = await _request(pool, start, end)
    second = await _request(pool, start, end)

    _assert_complete(first, tibber.between(start, end))
    _assert_complete(second, tibber.between(start, end))


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
async def test_concurrent_long_requests_are_both_complete(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber
) -> None:
    """Two requests running at once do not evict each other's answer."""
    await pool.get_sensor_data()
    ranges = [(_day("2026-11-01"), _day("2026-11-09")), (_day("2026-11-12"), _day("2026-11-20"))]

    answers = await asyncio.gather(*(_request(pool, start, end) for start, end in ranges))

    for answer, (start, end) in zip(answers, ranges, strict=True):
        _assert_complete(answer, tibber.between(start, end))


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
async def test_answer_reaching_into_the_next_gap_does_not_hide_the_rest(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber
) -> None:
    """A gap is fetched even where an earlier answer already delivered its first intervals."""
    await _request(pool, _day("2026-11-10") + timedelta(hours=3), _day("2026-11-10") + timedelta(hours=4))
    await _request(pool, _day("2026-11-11") + timedelta(hours=3), _day("2026-11-11") + timedelta(hours=4))
    tibber.extra_intervals = 8
    start, end = _day("2026-11-10"), _day("2026-11-13")

    intervals = await _request(pool, start, end)

    _assert_complete(intervals, tibber.between(start, end))


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
@pytest.mark.parametrize(
    "cached",
    [
        pytest.param(None, id="nothing cached inside the range"),
        pytest.param("2025-09-28", id="day before the change cached"),
        pytest.param("2025-10-03", id="day after the change cached"),
    ],
)
async def test_range_across_the_resolution_change_is_complete(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber, cached: str | None
) -> None:
    """Tibber sends quarter hours on both sides of 2025-10-01, and all of them come back."""
    await pool.get_sensor_data()
    for day in [cached] if cached else []:
        await _request(pool, _day(day), _day(day) + timedelta(days=1))
    start, end = _day("2025-09-27"), _day("2025-10-05")

    intervals = await _request(pool, start, end)

    _assert_complete(intervals, tibber.between(start, end))


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
@pytest.mark.parametrize(
    ("start", "end"),
    [
        pytest.param("2026-03-28", "2026-03-31", id="spring forward"),
        pytest.param("2026-10-24", "2026-10-27", id="fall back"),
        pytest.param("2026-03-20", "2026-04-05", id="spring forward, longer than the cache"),
        pytest.param("2026-10-15", "2026-11-05", id="fall back, longer than the cache"),
    ],
)
async def test_range_across_a_clock_change_is_complete(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber, start: str, end: str
) -> None:
    """The 23-hour and the 25-hour day are complete, twice in a row."""
    await pool.get_sensor_data()

    first = await _request(pool, _day(start), _day(end))
    second = await _request(pool, _day(start), _day(end))

    _assert_complete(first, tibber.between(_day(start), _day(end)))
    _assert_complete(second, tibber.between(_day(start), _day(end)))


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
@pytest.mark.parametrize("start", ["2026-10-25T02:30:00+02:00", "2026-10-25T02:30:00+01:00"])
async def test_range_starting_in_the_repeated_hour_starts_there(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber, start: str
) -> None:
    """02:30 exists twice in a fall-back night; the offset decides which one the range starts at."""
    begin = datetime.fromisoformat(start).astimezone(BERLIN)

    for _ in range(2):
        intervals = await _request(pool, begin, _day("2026-10-26"))
        _assert_complete(intervals, tibber.between(begin, _day("2026-10-26")))


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
@pytest.mark.parametrize("failing_call", [1, 3])
async def test_failing_call_in_a_long_request_raises(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber, failing_call: int
) -> None:
    """A lost connection fails the whole request and leaves the sensors' data and health alone."""
    before, _ = await pool.get_sensor_data()
    tibber.fail_on_range_call = failing_call

    with pytest.raises(TibberPricesApiClientCommunicationError):
        await _request(pool, _day("2026-12-08") - timedelta(days=480), _day("2026-12-08"))

    assert tibber.range_calls == failing_call
    assert pool.last_fetch_degraded is False
    assert pool.last_fetch_error is None
    assert await pool.get_sensor_data() == (before, False)


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
async def test_range_ending_within_an_interval_includes_it(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber
) -> None:
    """The interval the end falls into belongs to the range, also where everything before it is cached."""
    start = _day("2026-11-10")
    await _request(pool, start, start + timedelta(hours=8))
    end = start + timedelta(hours=8, minutes=2)

    _assert_complete(await _request(pool, start, end), tibber.between(start, end))


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
async def test_first_and_second_call_agree_on_a_revised_price(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber
) -> None:
    """An answer that brings a cached moment again with another price does not change it, now or later."""
    start, end = _day("2026-11-10"), _day("2026-11-12")
    middle = start + timedelta(hours=26)
    before = await _request(pool, middle, middle + timedelta(hours=4))
    expected = [{**node, "total": 0.9} for node in tibber.between(start, end)]
    position = expected.index({**before[0], "total": 0.9})
    expected[position : position + len(before)] = before
    tibber.nodes = [{**node, "total": 0.9} for node in tibber.nodes]
    tibber.extra_intervals = 8

    first = await _request(pool, start, end)
    second = await _request(pool, start, end)

    _assert_complete(first, expected)
    _assert_complete(second, expected)


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
@pytest.mark.parametrize("day", ["2026-03-29", "2026-10-25"])
@pytest.mark.parametrize("hours", [(0, 2), (1, 3), (2, 3), (2, 4), (3, 5)])
async def test_clock_change_with_part_of_the_night_cached(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber, day: str, hours: tuple[int, int]
) -> None:
    """Cached and fetched intervals of the night join without a gap or a duplicate."""
    midnight = _day(day).astimezone(UTC)
    await _request(pool, *(midnight + timedelta(hours=hour) for hour in hours))
    start, end = _day(day) - timedelta(days=1), _day(day) + timedelta(days=2)

    for _ in range(2):
        _assert_complete(await _request(pool, start, end), tibber.between(start, end))


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
@pytest.mark.parametrize("end", ["2026-10-25T02:30:00+02:00", "2026-10-25T02:30:00+01:00"])
async def test_range_ending_in_the_repeated_hour_ends_there(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber, end: str
) -> None:
    """The offset decides at which 02:30 the range ends, with the whole night cached or not."""
    start, stop = _day("2026-10-24"), datetime.fromisoformat(end).astimezone(BERLIN)

    _assert_complete(await _request(pool, start, stop), tibber.between(start, stop))
    await _request(pool, start, _day("2026-10-26"))
    _assert_complete(await _request(pool, start, stop), tibber.between(start, stop))


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
async def test_changing_an_answer_does_not_change_the_cache(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber
) -> None:
    """Callers work on their own copies, of fetched and of cached intervals alike."""
    start, end = _day("2026-10-24"), _day("2026-10-27")

    for _ in range(3):
        answer = await _request(pool, start, end)
        _assert_complete(answer, tibber.between(start, end))
        for interval in answer:
            interval["total"] = -1
            interval["startsAt"] = None


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
async def test_sensor_update_failing_halfway_keeps_what_it_has(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber
) -> None:
    """The cached days and the gap filled before the outage are served, and the next update closes the rest."""
    await pool.get_sensor_data()
    await _request(pool, _day("2026-11-28"), _day("2026-11-29"))
    start, end = _day("2026-11-26"), _day("2026-12-08")
    tibber.fail_on_range_call = tibber.range_calls + 2

    partial, api_called = await pool.get_intervals(start, end, track_degraded=True)

    recent = _day("2026-12-04")
    _assert_complete(partial, tibber.between(start, _day("2026-11-29")) + tibber.between(recent, end))
    assert api_called is False
    assert pool.last_fetch_degraded is True
    assert len((await pool.get_sensor_data())[0]) == SENSOR_DAYS

    complete, _ = await pool.get_intervals(start, end, track_degraded=True)

    _assert_complete(complete, tibber.between(start, end))
    assert pool.last_fetch_degraded is False


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
async def test_random_ranges_match_the_history(pool: TibberPricesIntervalPool, tibber: SimulatedTibber) -> None:
    """Any sequence of ranges on one pool returns what a plain list of all prices holds."""
    rng = random.Random(20261229)
    around = [_day(day) for day in ("2025-10-01", "2025-10-26", "2026-03-29", "2026-10-25", "2026-12-04")]
    await pool.get_sensor_data()

    for _ in range(150):
        start = rng.choice(around).astimezone(UTC) + timedelta(minutes=rng.randint(-14 * 1440, 1440))
        end = start + timedelta(minutes=rng.choice([rng.randint(1, 300), rng.randint(1, 20 * 1440)]))
        end = min(end, _day("2026-12-08").astimezone(UTC))
        answer = await _request(pool, start.astimezone(BERLIN), end.astimezone(BERLIN))
        _assert_complete(answer, tibber.between(start, end))
        assert _cached_total(pool) <= MAX_CACHE_SIZE


@pytest.mark.unit
@pytest.mark.parametrize(
    ("now", "count"),
    [
        pytest.param("2026-10-25T11:00:00+00:00", 388, id="fall back, on the day"),
        pytest.param("2026-10-26T11:00:00+00:00", 388, id="fall back, one day later"),
        pytest.param("2026-10-27T11:00:00+00:00", 388, id="fall back, two days later"),
        pytest.param("2026-10-28T11:00:00+00:00", 384, id="fall back, three days later"),
        pytest.param("2026-03-29T11:00:00+00:00", 380, id="spring forward, on the day"),
        pytest.param("2026-03-30T11:00:00+00:00", 380, id="spring forward, one day later"),
        pytest.param("2026-03-31T11:00:00+00:00", 380, id="spring forward, two days later"),
    ],
)
async def test_sensor_days_are_complete_around_a_clock_change(
    freezer: FrozenDateTimeFactory, pool: TibberPricesIntervalPool, tibber: SimulatedTibber, now: str, count: int
) -> None:
    """One request brings all intervals of the four days, each once, and the next update needs none."""
    freezer.move_to(now)
    today = dt_util.now(BERLIN).replace(hour=0, minute=0, second=0, microsecond=0)
    expected = tibber.between(today - timedelta(days=2), today + timedelta(days=2))
    assert len(expected) == count
    client = TibberPricesApiClient("test-access-token", MagicMock(), "test", dt_util.now)

    answer = await client.async_get_price_info(HOME_ID, USER_DATA)
    _assert_complete(answer["price_info"], expected)

    intervals, _ = await pool.get_sensor_data()
    _assert_complete(intervals, expected)
    assert await pool.get_sensor_data() == (expected, False)


REPEATED_HOUR = [
    pytest.param("2026-10-25T02:30:00+02:00", "2026-10-25T02:15:00+01:00", 3, id="ends earlier on the clock"),
    pytest.param("2026-10-25T02:30:00+02:00", "2026-10-25T02:30:00+01:00", 4, id="ends at the same time on the clock"),
    pytest.param("2026-10-25T02:00:00+01:00", "2026-10-25T02:45:00+01:00", 3, id="wholly in the second hour"),
    pytest.param("2026-10-25T02:00:00+02:00", "2026-10-25T02:45:00+02:00", 3, id="wholly in the first hour"),
    pytest.param("2026-10-25T01:00:00+02:00", "2026-10-25T02:30:00+01:00", 10, id="ends in the second hour"),
    pytest.param("2026-10-25T02:30:00+02:00", "2026-10-25T04:00:00+01:00", 10, id="starts in the first hour"),
]


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
@pytest.mark.parametrize(("start", "end", "count"), REPEATED_HOUR)
async def test_range_in_the_repeated_hour_is_complete_and_cached(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber, start: str, end: str, count: int
) -> None:
    """A range is measured in real time, and the second request for it needs no API call."""
    begin, stop = (datetime.fromisoformat(moment).astimezone(BERLIN) for moment in (start, end))
    expected = tibber.between(begin, stop)
    assert len(expected) == count

    _assert_complete(await _request(pool, begin, stop), expected)
    calls = tibber.range_calls
    _assert_complete(await _request(pool, begin, stop), expected)
    assert tibber.range_calls == calls


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
async def test_client_accepts_a_range_in_the_repeated_hour(tibber: SimulatedTibber) -> None:
    """The client and the routing measure a range in real time too."""
    start, end = (datetime(2026, 10, 25, 2, minute, tzinfo=BERLIN, fold=fold) for minute, fold in ((30, 0), (15, 1)))
    client = TibberPricesApiClient("test-access-token", MagicMock(), "test", dt_util.now)

    intervals = await get_price_intervals_for_range(client, HOME_ID, USER_DATA, start, end)

    _assert_complete(intervals, tibber.between(start, end))


@pytest.mark.integration
@pytest.mark.freeze_time(NOW)
async def test_schedule_uses_the_whole_night_the_clocks_go_back(
    hass: HomeAssistant, tibber: SimulatedTibber, init_integration: MockConfigEntry
) -> None:
    """From 01:00 to 04:00 there are four hours, enough for two tasks of two hours."""
    night = _day("2026-10-25")
    tasks = [{"name": name, "duration": {"hours": 2}} for name in ("first", "second")]

    response = await hass.services.async_call(
        DOMAIN,
        "find_cheapest_schedule",
        {
            "entry_id": init_integration.entry_id,
            "search_start": night.replace(hour=1),
            "search_end": night.replace(hour=4),
            "tasks": tasks,
        },
        blocking=True,
        return_response=True,
    )

    assert response is not None
    assert response["all_tasks_scheduled"] is True


@pytest.mark.integration
@pytest.mark.freeze_time(NOW)
async def test_schedule_rejects_what_does_not_fit_the_night_the_clocks_go_forward(
    hass: HomeAssistant, tibber: SimulatedTibber, init_integration: MockConfigEntry
) -> None:
    """From 01:00 to 04:00 there are only two hours, too few for a task of two and a half."""
    night = _day("2026-03-29")

    with pytest.raises(ServiceValidationError) as raised:
        await hass.services.async_call(
            DOMAIN,
            "find_cheapest_schedule",
            {
                "entry_id": init_integration.entry_id,
                "search_start": night.replace(hour=1),
                "search_end": night.replace(hour=4),
                "tasks": [{"name": "task", "duration": {"minutes": 150}}],
            },
            blocking=True,
            return_response=True,
        )

    assert raised.value.translation_key == "tasks_exceed_search_window"
    assert raised.value.translation_placeholders == {"total_minutes": "150", "window_minutes": "120"}


@pytest.mark.integration
@pytest.mark.freeze_time(NOW)
@pytest.mark.parametrize(("start", "end", "count"), REPEATED_HOUR)
async def test_actions_answer_for_the_repeated_hour(
    hass: HomeAssistant, tibber: SimulatedTibber, init_integration: MockConfigEntry, start: str, end: str, count: int
) -> None:
    """Neither rejected as ending before it starts nor treated as empty."""
    begin, stop = datetime.fromisoformat(start), datetime.fromisoformat(end)
    search = {"entry_id": init_integration.entry_id, "search_start": begin, "search_end": stop}

    prices = await _get_price(hass, init_integration, begin, stop)
    block = await hass.services.async_call(
        DOMAIN, "find_cheapest_block", {**search, "duration": {"minutes": 45}}, blocking=True, return_response=True
    )
    hours = await hass.services.async_call(
        DOMAIN, "find_cheapest_hours", {**search, "duration": {"minutes": 45}}, blocking=True, return_response=True
    )
    tasks = [{"name": "task", "duration": {"minutes": 45}}]
    schedule = await hass.services.async_call(
        DOMAIN, "find_cheapest_schedule", {**search, "tasks": tasks}, blocking=True, return_response=True
    )
    battery = {"current_soc_kwh": 0, "target_soc_kwh": 1, "must_reach_soc_kwh": 1, "max_charge_power_w": 4000}
    plan = await hass.services.async_call(
        DOMAIN, "plan_charging", {**search, **battery, "must_reach_by": stop}, blocking=True, return_response=True
    )

    _assert_complete(prices["price_info"], tibber.between(begin, stop))
    assert prices["interval_count"] == count
    assert block is not None
    assert block["window_found"] is True
    assert hours is not None
    assert hours["intervals_found"] is True
    assert schedule is not None
    assert schedule["all_tasks_scheduled"] is True
    assert plan is not None
    assert plan["intervals_found"] is True


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
@pytest.mark.parametrize(("days", "pages"), [(7, 1), (8, 2), (30, 5)])
@pytest.mark.parametrize("minutes", [0, 15, 507])
async def test_pages_join_without_a_gap_or_a_request_too_many(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber, days: int, pages: int, minutes: int
) -> None:
    """Every page continues where the one before ended, also when the range begins within an hour."""
    start = _day("2026-06-01") + timedelta(minutes=minutes)
    end = start + timedelta(days=days)

    intervals = await _request(pool, start, end)

    _assert_complete(intervals, tibber.between(start, end))
    assert tibber.range_calls in (pages, pages + (minutes % 60 > 0))


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
@pytest.mark.parametrize(
    ("hole", "reported"),
    [
        pytest.param(("2026-11-10", "2026-11-11"), True, id="in the middle"),
        pytest.param(("2026-11-20", "2026-12-01"), True, id="up to the end"),
        pytest.param(("2025-07-01", "2026-11-10"), False, id="before the contract began"),
        pytest.param(("2025-07-01", "2026-12-08"), False, id="no prices at all"),
    ],
)
async def test_missing_prices_are_left_out_and_reported(
    pool: TibberPricesIntervalPool,
    tibber: SimulatedTibber,
    caplog: pytest.LogCaptureFixture,
    hole: tuple[str, str],
    reported: bool,
) -> None:
    """What Tibber has is returned; a hole in it is logged, the time before the first price is not."""
    tibber.remove(*(_day(day) for day in hole))
    start, end = _day("2026-11-01"), _day("2026-12-01")

    intervals = await _request(pool, start, end)

    _assert_complete(intervals, tibber.between(start, end))
    assert ("Tibber has no prices for 1 part(s)" in caplog.text) is reported


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
async def test_prices_still_to_come_are_not_reported(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber, caplog: pytest.LogCaptureFixture
) -> None:
    """Tomorrow is not a hole before Tibber publishes it."""
    tibber.remove(_day("2026-12-07"), _day("2026-12-08"))
    start, end = _day("2026-11-01"), _day("2026-12-08")

    _assert_complete(await _request(pool, start, end), tibber.between(start, end))
    assert "Tibber has no prices" not in caplog.text


@pytest.mark.unit
@pytest.mark.freeze_time(NOW)
async def test_page_that_repeats_itself_ends_the_request(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber, caplog: pytest.LogCaptureFixture
) -> None:
    """An answer that never gets further is asked for twice, not forever."""
    tibber.repeat_first_page = True
    start = _day("2026-11-01")

    intervals = await _request(pool, start, _day("2026-12-01"))

    _assert_complete(intervals, tibber.between(start, start + timedelta(days=7)))
    assert tibber.range_calls == 2
    assert "Tibber has no prices for 1 part(s)" in caplog.text


@pytest.mark.integration
@pytest.mark.freeze_time(NOW)
@pytest.mark.parametrize(
    "cheap", [pytest.param("2025-09-10T03:00", id="September 2025"), pytest.param("2025-09-30T23:00", id="change")]
)
async def test_searches_find_the_cheapest_two_hours_before_october_2025(
    hass: HomeAssistant, tibber: SimulatedTibber, init_integration: MockConfigEntry, cheap: str
) -> None:
    """Time and cost are right for prices that changed once an hour, and across the change."""
    begin = datetime.fromisoformat(cheap).replace(tzinfo=BERLIN)
    window = {node["startsAt"] for node in tibber.between(begin, begin + timedelta(hours=2))}
    tibber.nodes = [{**node, "total": 0.05 if node["startsAt"] in window else 0.30} for node in tibber.nodes]
    search = {
        "entry_id": init_integration.entry_id,
        "search_start": begin - timedelta(days=9),
        "search_end": begin + timedelta(days=9),
    }
    two_hours = {"duration": {"hours": 2}}

    async def call(action: str, data: dict[str, Any]) -> Any:
        return await hass.services.async_call(DOMAIN, action, {**search, **data}, blocking=True, return_response=True)

    block = (await call("find_cheapest_block", two_hours))["window"]
    hours = (await call("find_cheapest_hours", two_hours))["schedule"]
    task = (await call("find_cheapest_schedule", {"tasks": [{"name": "task", **two_hours}]}))["tasks"][0]
    battery = {"current_soc_kwh": 0, "target_soc_kwh": 8, "max_charge_power_w": 4000}
    plan = (await call("plan_charging", battery))["charging"]

    for found in (block, hours["segments"][0], task, plan["schedule"]["segments"][0]):
        assert found["start"] == begin.isoformat()
        assert len(found["intervals"]) == 8
    assert block["estimated_total_cost"] == pytest.approx(2 * 5)
    assert hours["estimated_total_cost"] == pytest.approx(2 * 5)
    assert plan["total_duration_minutes"] == 120
    assert plan["total_cost"] == pytest.approx(8 * 5)


@pytest.mark.integration
@pytest.mark.freeze_time(NOW)
@pytest.mark.parametrize("days", [11, 60, 120, 480])
async def test_get_price_returns_every_interval_of_a_long_range(
    hass: HomeAssistant, tibber: SimulatedTibber, init_integration: MockConfigEntry, days: int
) -> None:
    """The action reports success only with the whole range."""
    end = _day("2026-12-08")
    start = end - timedelta(days=days)

    response = await _get_price(hass, init_integration, start, end)

    assert response["success"] is True
    assert response["interval_count"] == len(response["price_info"])
    _assert_complete(response["price_info"], tibber.between(start, end))


@pytest.mark.integration
@pytest.mark.freeze_time(NOW)
async def test_get_price_reports_no_partial_success(
    hass: HomeAssistant, tibber: SimulatedTibber, init_integration: MockConfigEntry
) -> None:
    """An outage in the middle of a long request is an answer without data, and the sensors keep their state."""
    states = {state.entity_id: state.state for state in hass.states.async_all()}
    tibber.fail_on_range_call = tibber.range_calls + 3

    response = await _get_price(hass, init_integration, _day("2025-08-15"), _day("2026-12-08"))

    assert response["success"] is False
    assert response["reason"] == "price_data_unavailable"
    assert response["price_info"] == []
    assert {state.entity_id: state.state for state in hass.states.async_all()} == states


@pytest.mark.integration
@pytest.mark.freeze_time(NOW)
async def test_cheapest_block_of_a_long_range_is_found(
    hass: HomeAssistant, tibber: SimulatedTibber, init_integration: MockConfigEntry
) -> None:
    """The cheapest hour of the range wins, however far back it lies."""
    cheapest = _day("2026-11-12")
    cheap = {node["startsAt"] for node in tibber.between(cheapest, cheapest + timedelta(hours=1))}
    tibber.nodes = [{**node, "total": 0.01} if node["startsAt"] in cheap else node for node in tibber.nodes]

    response = await hass.services.async_call(
        DOMAIN,
        "find_cheapest_block",
        {
            "entry_id": init_integration.entry_id,
            "duration": {"hours": 1},
            "search_start": _day("2026-11-08"),
            "search_end": _day("2026-12-08"),
        },
        blocking=True,
        return_response=True,
    )

    assert response is not None
    window: Any = response["window"]
    assert window["start"] == cheapest.isoformat()


@pytest.mark.integration
@pytest.mark.freeze_time(NOW)
@pytest.mark.parametrize(("days", "in_event_loop"), [(3, True), (12, False)])
@pytest.mark.parametrize(
    ("action", "search", "data"),
    [
        ("find_cheapest_block", "find_cheapest_contiguous_window", {"duration": {"hours": 1}}),
        ("find_cheapest_hours", "find_cheapest_n_intervals", {"duration": {"hours": 1}}),
        ("find_cheapest_schedule", "find_cheapest_contiguous_window", {"tasks": [{"name": "a", "duration": "01:00"}]}),
        (
            "plan_charging",
            "find_cheapest_n_intervals",
            {"current_soc_kwh": 1, "target_soc_kwh": 5, "max_charge_power_w": 4000},
        ),
    ],
)
async def test_long_search_leaves_the_event_loop(
    hass: HomeAssistant,
    tibber: SimulatedTibber,
    init_integration: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
    action: str,
    search: str,
    data: dict[str, Any],
    days: int,
    in_event_loop: bool,
) -> None:
    """A search over more than the sensor days runs in a worker thread, a short one right away."""
    target = f"custom_components.tibber_prices.service_actions.{action}.{search}"
    threads: list[int] = []

    def record(original: Any, *args: Any, **kwargs: Any) -> Any:
        threads.append(threading.get_ident())
        return original(*args, **kwargs)

    monkeypatch.setattr(target, partial(record, getattr(price_window, search)))
    end = _day("2026-12-08")

    response = await hass.services.async_call(
        DOMAIN,
        action,
        {"entry_id": init_integration.entry_id, "search_start": end - timedelta(days=days), "search_end": end, **data},
        blocking=True,
        return_response=True,
    )

    assert response is not None
    assert response["success"] is True
    assert {thread == threading.get_ident() for thread in threads} == {in_event_loop}


async def _get_price(hass: HomeAssistant, entry: MockConfigEntry, start: datetime, end: datetime) -> dict[str, Any]:
    response = await hass.services.async_call(
        DOMAIN,
        "get_price",
        {"entry_id": entry.entry_id, "start_time": start, "end_time": end},
        blocking=True,
        return_response=True,
    )
    assert response is not None
    return dict(response)


NEXT_WEEK = "2026-12-12"


def _calls(tibber: SimulatedTibber) -> int:
    return tibber.range_calls + tibber.recent_calls


@pytest.mark.unit
@pytest.mark.freeze_time("2026-12-06T08:00:00+00:00")
async def test_days_nobody_can_have_published_are_not_requested(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber
) -> None:
    """In the morning, a range over a week is answered from the prices of today."""
    today, tomorrow = _day("2026-12-06"), _day("2026-12-07")
    tibber.remove(tomorrow, _day("2026-12-08"))

    for _ in range(3):
        _assert_complete(await _request(pool, today, _day(NEXT_WEEK)), tibber.between(today, tomorrow))
    assert await _request(pool, tomorrow, _day(NEXT_WEEK)) == []

    assert _calls(tibber) == 1


@pytest.mark.unit
async def test_a_late_tomorrow_is_requested_again_after_five_minutes(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber, freezer: FrozenDateTimeFactory
) -> None:
    """Several plans in a row cost one request, and the sensors keep their own times."""
    freezer.move_to("2026-12-06T13:00:00+00:00")
    today, end = _day("2026-12-06"), _day("2026-12-08")
    published = tibber.between(today, end)
    known, starts = tibber.nodes, tibber._starts  # noqa: SLF001 - restored below
    tibber.remove(_day("2026-12-07"), end)

    for _ in range(3):
        await _request(pool, today, _day(NEXT_WEEK))
    assert _calls(tibber) == 1
    await pool.get_sensor_data()
    assert _calls(tibber) == 2

    tibber.nodes, tibber._starts = known, starts  # noqa: SLF001
    freezer.tick(timedelta(minutes=6))
    _assert_complete(await _request(pool, today, _day(NEXT_WEEK)), published)
    assert _calls(tibber) == 3

    await _request(pool, today, _day(NEXT_WEEK))
    assert _calls(tibber) == 3


@pytest.mark.unit
async def test_tomorrow_is_requested_from_noon(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber, freezer: FrozenDateTimeFactory
) -> None:
    """Prices that come earlier than usual are not missed."""
    freezer.move_to("2026-12-06T08:00:00+00:00")
    today, end = _day("2026-12-06"), _day("2026-12-08")
    published = tibber.between(today, end)
    known, starts = tibber.nodes, tibber._starts  # noqa: SLF001 - restored below
    tibber.remove(_day("2026-12-07"), end)
    await _request(pool, today, end)

    tibber.nodes, tibber._starts = known, starts  # noqa: SLF001
    freezer.move_to("2026-12-06T11:00:00+00:00")

    _assert_complete(await _request(pool, today, end), published)


@pytest.mark.unit
async def test_a_failed_request_does_not_count_as_an_answer_about_tomorrow(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber, mock_api: AsyncMock, freezer: FrozenDateTimeFactory
) -> None:
    """The next action asks again at once."""
    freezer.move_to("2026-12-06T13:00:00+00:00")
    today, end = _day("2026-12-06"), _day("2026-12-08")
    mock_api.side_effect = TibberPricesApiClientCommunicationError("Connection lost")
    with pytest.raises(TibberPricesApiClientCommunicationError):
        await _request(pool, today, end)

    mock_api.side_effect = tibber.answer

    _assert_complete(await _request(pool, today, end), tibber.between(today, end))


@pytest.mark.unit
@pytest.mark.freeze_time("2026-12-06T23:30:00+00:00")
async def test_today_is_the_day_of_the_home(pool: TibberPricesIntervalPool, tibber: SimulatedTibber) -> None:
    """Shortly after midnight in Berlin the new day is requested, although it is still the old one in UTC."""
    today, end = _day("2026-12-07"), _day("2026-12-08")

    _assert_complete(await _request(pool, today, _day(NEXT_WEEK)), tibber.between(today, end))
