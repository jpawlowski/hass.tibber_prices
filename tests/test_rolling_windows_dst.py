"""Rolling windows and horizons across 25 October 2026 in Europe/Berlin, when 02:00-03:00 repeats."""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
from custom_components.tibber_prices.entity_utils.icons import get_price_level_for_icon
from custom_components.tibber_prices.sensor.attributes.future import add_next_avg_attributes
from custom_components.tibber_prices.sensor.attributes.interval import _get_interval_data_for_attributes
from custom_components.tibber_prices.sensor.attributes.volatility import get_prices_for_volatility
from custom_components.tibber_prices.sensor.attributes.window_24h import add_average_price_attributes
from custom_components.tibber_prices.service_actions.helpers import (
    ceil_to_next_quarter_hour,
    ceil_to_quarter_hour,
    resolve_search_range,
)
from custom_components.tibber_prices.utils.average import (
    calculate_leading_24h_max,
    calculate_leading_24h_mean,
    calculate_leading_24h_min,
    calculate_trailing_24h_max,
    calculate_trailing_24h_mean,
    calculate_trailing_24h_min,
)
from custom_components.tibber_prices.utils.price import (
    calculate_trailing_average_for_interval,
    enrich_price_info_with_differences,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

BERLIN = ZoneInfo("Europe/Berlin")
FIRST = datetime(2026, 10, 23, 22, 0, tzinfo=UTC)  # 24 October, 00:00 CEST
COUNT = (24 + 25 + 24) * 4  # 24 to 26 October, the middle day 25 hours long
BACK_24H = timedelta(hours=-24)


def _utc(day: int, hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, second, tzinfo=UTC)


def _home(moment: datetime) -> datetime:
    return moment.astimezone(BERLIN)


# Second 02:15, CET (01:15 UTC); first 02:15, CEST (00:15 UTC); midnights before and after the 25-hour day
SECOND_0215 = _utc(25, 1, 15)
FIRST_0215 = _utc(25, 0, 15)
MIDNIGHT_25TH = _utc(24, 22)
MIDNIGHT_26TH = _utc(25, 23)


@pytest.fixture(autouse=True, params=[UTC, BERLIN], ids=["ha_utc", "ha_berlin"])
def home_assistant_zone(request: pytest.FixtureRequest) -> Iterator[None]:
    """Run Home Assistant in UTC (Docker's default) and in the home's own zone."""
    previous = dt_util.get_default_time_zone()
    dt_util.set_default_time_zone(request.param)
    yield
    dt_util.set_default_time_zone(previous)


def _intervals() -> list[dict]:
    """Quarter hours of 24 to 26 October in the home's zone; each total is the interval's index."""
    return [
        {"startsAt": _home(FIRST + timedelta(minutes=15 * i)), "total": float(i), "level": f"L{i}"}
        for i in range(COUNT)
    ]


def _index(moment: datetime) -> int:
    return int((moment - FIRST) / timedelta(minutes=15))


def _expected(start: datetime, end: datetime) -> list[float]:
    """Totals of the intervals starting in [start, end), counted in real time."""
    return [float(i) for i in range(max(_index(start), 0), min(_index(end), COUNT))]


def _time(now_utc: datetime) -> TibberPricesTimeService:
    return TibberPricesTimeService(_home(now_utc), home_timezone=BERLIN)


def _coordinator(now_utc: datetime) -> Mock:
    return Mock(data={"priceInfo": _intervals(), "referenceTime": _home(now_utc)})


ANCHORS = pytest.mark.parametrize(
    "anchor",
    [SECOND_0215, FIRST_0215, MIDNIGHT_25TH, MIDNIGHT_26TH],
    ids=["second_0215", "first_0215", "midnight_25th", "midnight_26th"],
)


@pytest.mark.unit
@ANCHORS
def test_enrichment_trailing_average_spans_24_real_hours(anchor: datetime) -> None:
    """The enrichment's trailing average covers the 96 quarter hours before the interval."""
    expected = _expected(anchor - timedelta(hours=24), anchor)

    average = calculate_trailing_average_for_interval(_home(anchor), _intervals())

    assert average == _mean(expected)


@pytest.mark.unit
def test_enrichment_rates_every_interval_with_24_real_hours_behind_it() -> None:
    """Starting at midnight before the 25-hour day, 23:00 CET already has a full lookback and gets rated."""
    intervals = [interval for interval in _intervals() if dt_util.as_utc(interval["startsAt"]) >= MIDNIGHT_25TH]

    enrich_price_info_with_differences(intervals)

    rated = [dt_util.as_utc(i["startsAt"]) for i in intervals if i.get("difference") is not None]
    assert rated[0] == MIDNIGHT_25TH + timedelta(hours=24)


def _mean(prices: list[float]) -> float:
    return sum(prices) / len(prices)


@pytest.mark.unit
@ANCHORS
@pytest.mark.parametrize(
    ("calculate", "aggregate", "start_offset"),
    [
        (lambda *a, **k: calculate_trailing_24h_mean(*a, **k)[0], _mean, BACK_24H),
        (calculate_trailing_24h_min, min, BACK_24H),
        (calculate_trailing_24h_max, max, BACK_24H),
        (lambda *a, **k: calculate_leading_24h_mean(*a, **k)[0], _mean, timedelta(0)),
        (calculate_leading_24h_min, min, timedelta(0)),
        (calculate_leading_24h_max, max, timedelta(0)),
    ],
    ids=["trailing_mean", "trailing_min", "trailing_max", "leading_mean", "leading_min", "leading_max"],
)
def test_24h_windows_span_24_real_hours(
    anchor: datetime, calculate: Callable, aggregate: Callable[[list[float]], float], start_offset: timedelta
) -> None:
    """Trailing and leading mean, minimum and maximum cover 24 real hours, the repeated hour included."""
    start = anchor + start_offset
    expected = _expected(start, start + timedelta(hours=24))

    assert calculate(_intervals(), _home(anchor), time=_time(anchor)) == aggregate(expected)


@pytest.mark.unit
@pytest.mark.parametrize("now", [SECOND_0215 + timedelta(minutes=5), MIDNIGHT_26TH + timedelta(minutes=5)])
def test_time_service_windows_span_24_real_hours(now: datetime) -> None:
    """Trailing and leading windows end and start 24 real hours from the current interval."""
    time = _time(now)
    current = now - timedelta(minutes=5)

    trailing = time.get_trailing_window(24)
    leading = time.get_leading_window(24)

    assert [dt_util.as_utc(t) for t in trailing] == [current - timedelta(hours=24), current]
    assert [dt_util.as_utc(t) for t in leading] == [current, current + timedelta(hours=24)]
    assert trailing[0].tzinfo == leading[1].tzinfo == BERLIN


@pytest.mark.unit
@ANCHORS
@pytest.mark.parametrize(
    ("key", "start_offset"),
    [("trailing_price_average", BACK_24H), ("leading_price_average", timedelta(0))],
    ids=["trailing", "leading"],
)
def test_window_24h_attributes_count_96_intervals(anchor: datetime, key: str, start_offset: timedelta) -> None:
    """The trailing and leading 24 h sensors report 96 intervals and start where the window starts."""
    now = anchor + timedelta(minutes=5)
    start = anchor + start_offset
    attributes: dict = {}

    add_average_price_attributes(attributes, key, _coordinator(now), time=_time(now))

    assert attributes["interval_count"] == len(_expected(start, start + timedelta(hours=24)))
    assert dt_util.as_utc(attributes["timestamp"]) == max(start, FIRST)


@pytest.mark.unit
def test_next_avg_window_spans_real_hours() -> None:
    """From the first 02:20, the next three hours are twelve quarter hours, through the repeated hour."""
    now = FIRST_0215 + timedelta(minutes=5)
    attributes: dict = {}

    add_next_avg_attributes(attributes, "next_avg_3h", _coordinator(now), time=_time(now))

    assert attributes["interval_count"] == 12
    assert dt_util.as_utc(attributes["timestamp"]) == FIRST_0215 + timedelta(minutes=15)


@pytest.mark.unit
@pytest.mark.parametrize("now", [MIDNIGHT_25TH, SECOND_0215])
def test_volatility_next_24h_spans_24_real_hours(now: datetime) -> None:
    """Rolling volatility over the next 24 hours takes 96 quarter hours."""
    prices = get_prices_for_volatility("next_24h", _coordinator(now).data, time=_time(now))

    assert prices == _expected(now, now + timedelta(hours=24))


@pytest.mark.unit
def test_next_hour_attributes_point_one_real_hour_ahead() -> None:
    """From the first 02:20 the next hour is the second 02:15, not 03:15."""
    now = FIRST_0215 + timedelta(minutes=5)
    attributes: dict = {}

    interval = _get_interval_data_for_attributes(
        "next_hour_average_price", _coordinator(now), attributes, time=_time(now)
    )

    assert interval is not None
    assert dt_util.as_utc(interval["startsAt"]) == SECOND_0215


@pytest.mark.unit
@pytest.mark.parametrize(("offset", "expected"), [(1, _utc(25, 1)), (-1, _utc(25, 0, 30))])
def test_icon_level_steps_real_quarter_hours(offset: int, expected: datetime) -> None:
    """From the first 02:50 the next interval is the second 02:00, not 03:00."""
    now = _utc(25, 0, 50)

    level = get_price_level_for_icon(_coordinator(now).data, interval_offset=offset, time=_time(now))

    assert level == f"L{_index(expected)}"


@pytest.mark.unit
def test_horizon_and_durations_count_real_time() -> None:
    """From the first 02:30 the second 02:15 lies 45 minutes ahead, inside a one-hour horizon."""
    time = _time(_utc(25, 0, 30))
    second_0215 = _home(SECOND_0215)

    assert time.is_time_within_horizon(second_0215, hours=1)
    assert time.minutes_until(second_0215) == 45
    assert time.minutes_until_rounded(second_0215) == 45
    assert _time(SECOND_0215).hours_since(_home(_utc(25, 0, 30))) == 0.75


@pytest.mark.unit
@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        (_utc(25, 0, 59, 59), _utc(25, 1)),  # first 02:59:59 rounds to the second 02:00
        (_utc(25, 1, 59, 59), _utc(25, 2)),  # second 02:59:59 rounds to 03:00
        (_utc(25, 22, 59, 59), _utc(25, 23)),  # 23:59:59 rounds to the next midnight
        (_utc(25, 1, 0, 1), _utc(25, 1)),  # just after the second 02:00 stays there
    ],
)
def test_round_near_the_next_boundary_takes_the_real_next(moment: datetime, expected: datetime) -> None:
    """Jitter just before a boundary rounds to the boundary that really follows."""
    time = _time(moment)

    assert dt_util.as_utc(time.round_to_nearest_quarter(_home(moment))) == expected


@pytest.mark.unit
@pytest.mark.parametrize(
    ("ceil", "moment", "expected"),
    [
        (ceil_to_quarter_hour, _utc(25, 0, 50), _utc(25, 1)),
        (ceil_to_quarter_hour, _utc(25, 0, 45), _utc(25, 0, 45)),
        (ceil_to_next_quarter_hour, _utc(25, 0, 45), _utc(25, 1)),
        (ceil_to_next_quarter_hour, _utc(25, 1, 45), _utc(25, 2)),
    ],
)
def test_quarter_hour_ceil_steps_into_the_repeated_hour(
    ceil: Callable[[datetime], datetime], moment: datetime, expected: datetime
) -> None:
    """Ceiling the first 02:4x reaches the second 02:00, a quarter hour later."""
    result = ceil(_home(moment))

    assert dt_util.as_utc(result) == expected
    assert result.tzinfo == BERLIN


@pytest.mark.unit
@pytest.mark.parametrize(
    ("call_data", "expected"),
    [
        ({"search_scope": "next_24h"}, (MIDNIGHT_25TH, MIDNIGHT_25TH + timedelta(hours=24))),
        ({"search_scope": "next_48h"}, (MIDNIGHT_25TH, MIDNIGHT_25TH + timedelta(hours=48))),
        (
            {"search_start_offset_minutes": 150, "search_end_offset_minutes": 210},
            (MIDNIGHT_25TH + timedelta(minutes=150), MIDNIGHT_25TH + timedelta(minutes=210)),
        ),
    ],
    ids=["next_24h", "next_48h", "offsets"],
)
def test_search_range_offsets_count_real_time(call_data: dict, expected: tuple[datetime, datetime]) -> None:
    """Rolling scopes and minute offsets from midnight before the 25-hour day count real time."""
    start, end = resolve_search_range(call_data, _home(MIDNIGHT_25TH), BERLIN)

    assert (dt_util.as_utc(start), dt_util.as_utc(end)) == expected


@pytest.mark.unit
def test_search_range_across_the_repeated_hour_is_ordered_in_real_time() -> None:
    """From the first 02:40 to the second 02:10 is a valid range; the reverse is not."""
    now = _home(MIDNIGHT_25TH)
    first_0240, second_0210 = _home(_utc(25, 0, 40)), _home(_utc(25, 1, 10))

    start, end = resolve_search_range({"search_start": first_0240, "search_end": second_0210}, now, BERLIN)

    assert (dt_util.as_utc(start), dt_util.as_utc(end)) == (_utc(25, 0, 30), _utc(25, 1, 15))
    with pytest.raises(ServiceValidationError):
        resolve_search_range({"search_start": second_0210, "search_end": first_0240}, now, BERLIN)
