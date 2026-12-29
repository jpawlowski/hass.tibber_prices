"""Long ranges come back complete from the interval pool, whatever its cache limit and the API's answers."""

import asyncio
import base64
from bisect import bisect_left
from datetime import UTC, datetime, timedelta
import re
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from zoneinfo import ZoneInfo

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.api.client import TibberPricesApiClient
from custom_components.tibber_prices.api.exceptions import TibberPricesApiClientCommunicationError
from custom_components.tibber_prices.api.queries import TibberPricesQueryType
from custom_components.tibber_prices.const import DOMAIN
from custom_components.tibber_prices.coordinator.interval_pool.garbage_collector import MAX_CACHE_SIZE
from custom_components.tibber_prices.coordinator.interval_pool.manager import TibberPricesIntervalPool
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

BERLIN = ZoneInfo("Europe/Berlin")
HOME_ID = "home-1"
USER_DATA: dict[str, Any] = {"viewer": {"homes": [{"id": HOME_ID, "timeZone": "Europe/Berlin"}]}}
NOW = "2026-12-06T11:00:00+00:00"
QUARTER_HOURLY_SINCE = datetime(2025, 10, 1, tzinfo=BERLIN)
SENSOR_DAYS = 4 * 96
# Tibber pages long answers; the size only has to be smaller than the ranges tested.
PAGE_SIZE = 2000


def _day(value: str) -> datetime:
    """Return midnight in Berlin of an ISO date."""
    return datetime.fromisoformat(value).replace(tzinfo=BERLIN)


class SimulatedTibber:
    """Tibber's price history below the real client: hourly before 2025-10-01, quarter-hourly since."""

    def __init__(self, first: str = "2025-07-01", end: str = "2026-12-08") -> None:
        """Create prices for every interval from ``first`` up to midnight of ``end``."""
        self._starts: list[datetime] = []
        self.nodes: list[dict[str, Any]] = []
        self.range_calls = 0
        self.recent_calls = 0
        self.fail_on_range_call: int | None = None
        self.extra_intervals = 0
        self.viewer: dict[str, Any] = {}
        start, last = _day(first).astimezone(UTC), _day(end).astimezone(UTC)
        while start < last:
            self._starts.append(start)
            self.nodes.append(
                {
                    "startsAt": start.astimezone(BERLIN).isoformat(),
                    "total": round(0.2 + len(self.nodes) % 97 / 1000, 4),
                    "energy": 0.1,
                    "tax": 0.1,
                    "level": "NORMAL",
                }
            )
            start += timedelta(minutes=15 if start >= QUARTER_HOURLY_SINCE else 60)

    def between(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        """Return the intervals starting in [start, end)."""
        return self.nodes[self._position(start) : self._position(end)]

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
        first = self._position(datetime.fromisoformat(base64.b64decode(match[2]).decode()))
        subscription: dict[str, Any] = {}
        if query_type is TibberPricesQueryType.PRICE_INFO_RANGE:
            self.range_calls += 1
            if self.range_calls == self.fail_on_range_call:
                msg = "Connection lost"
                raise TibberPricesApiClientCommunicationError(msg)
            wanted = int(match[1]) + self.extra_intervals
            nodes = self.nodes[first : first + min(wanted, PAGE_SIZE)]
        else:
            self.recent_calls += 1
            nodes = self.nodes[first : first + int(match[1])]
            today = dt_util.now(BERLIN).replace(hour=0, minute=0, second=0, microsecond=0)
            subscription["priceInfo"] = {
                "today": self.between(today, today + timedelta(days=1)),
                "tomorrow": self.between(today + timedelta(days=1), today + timedelta(days=2)),
            }
        end = self._starts[first + len(nodes)] if first + len(nodes) < len(self._starts) else None
        subscription["priceInfoRange"] = {
            "pageInfo": {
                "count": len(nodes),
                "hasNextPage": end is not None,
                "endCursor": base64.b64encode(end.isoformat().encode()).decode() if end else None,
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
        pytest.param("2025-09-28", id="hourly day cached"),
        pytest.param("2025-10-03", id="quarter-hourly day cached"),
    ],
)
async def test_range_across_the_resolution_change_is_complete(
    pool: TibberPricesIntervalPool, tibber: SimulatedTibber, cached: str | None
) -> None:
    """Hourly prices before 2025-10-01 and quarter-hourly ones after it come back together."""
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
@pytest.mark.parametrize(
    "now",
    [
        pytest.param("2026-10-25T11:00:00+00:00", id="on the day"),
    ],
)
async def test_sensor_days_are_complete_around_the_fall_back_day(
    freezer: Any, pool: TibberPricesIntervalPool, tibber: SimulatedTibber, now: str
) -> None:
    """The sensor window holds all 100 intervals of the 25-hour day."""
    freezer.move_to(now)
    today = dt_util.now(BERLIN).replace(hour=0, minute=0, second=0, microsecond=0)

    intervals, _ = await pool.get_sensor_data()

    _assert_complete(intervals, tibber.between(today - timedelta(days=2), today + timedelta(days=2)))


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
