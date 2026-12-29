"""Large isolated spikes are smoothed, clusters, steps and ramps are not."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
from custom_components.tibber_prices.logic.period_handlers.core import calculate_periods
from custom_components.tibber_prices.logic.period_handlers.outlier_filtering import filter_price_outliers
from custom_components.tibber_prices.logic.period_handlers.types import TibberPricesPeriodConfig

pytestmark = pytest.mark.unit

DAY = datetime(2026, 12, 6, tzinfo=ZoneInfo("Europe/Berlin"))
PHASE_START = 40
SPIKE_AT = 46
# Quarter-hourly noise around a constant price, in ct
NOISE = (0.0, 0.3, -0.2, 0.1, -0.3, 0.2)


def _intervals(prices: list[float]) -> list[dict]:
    """Return the prices, in ct, as consecutive quarter hours from midnight."""
    return [
        {"startsAt": DAY + timedelta(minutes=15 * i), "total": price / 100, "level": "NORMAL"}
        for i, price in enumerate(prices)
    ]


def _smoothed(prices: list[float], *, reverse_sort: bool | None = None) -> dict[int, float]:
    """Return the smoothed positions and their new prices, in ct."""
    result = filter_price_outliers(_intervals(prices), reverse_sort=reverse_sort)
    return {i: interval["total"] * 100 for i, interval in enumerate(result) if interval.get("_smoothed")}


def _embedded(pattern: list[float]) -> list[float]:
    """Put a pattern into a volatile day whose extremes, 10 and 60 ct, lie far away from it."""
    return [10.0, 60.0, *([30.0, 45.0] * 6), *pattern, *([45.0, 30.0] * 6)]


PATTERN_START = 14


def _day(phase: float, spike: float, rest: float) -> list[dict]:
    """A day at ``rest`` with three hours at ``phase`` from 10:00, interrupted by one quarter hour at 11:30."""
    prices = [rest + NOISE[i % 6] for i in range(96)]
    prices[PHASE_START : PHASE_START + 12] = [phase + NOISE[i % 6] for i in range(12)]
    prices[SPIKE_AT] = spike
    prices[4] = 60.0
    prices[90] = 10.0
    return _intervals(prices)


@pytest.mark.parametrize(
    ("reverse_sort", "phase", "spike", "rest"),
    [
        pytest.param(False, 15.0, 30.0, 40.0, id="spike-in-a-cheap-phase"),
        pytest.param(True, 55.0, 40.0, 30.0, id="dip-in-an-expensive-phase"),
    ],
)
def test_one_large_spike_does_not_cut_a_period(*, reverse_sort: bool, phase: float, spike: float, rest: float) -> None:
    """The phase is one period, which reports the spike at its real price."""
    config = TibberPricesPeriodConfig(
        reverse_sort=reverse_sort, flex=0.30, min_distance_from_avg=5.0, min_period_length=60
    )

    result = calculate_periods(
        _day(phase, spike, rest), config=config, time=TibberPricesTimeService(DAY + timedelta(hours=9))
    )

    assert [(p["start"].strftime("%H:%M"), p["end"].strftime("%H:%M")) for p in result["periods"]] == [
        ("10:00", "13:00")
    ]
    period = result["periods"][0]
    assert period["period_interval_smoothed_count"] == 1
    assert period["price_min" if reverse_sort else "price_max"] == pytest.approx(spike / 100)
    prices = [phase + NOISE[i % 6] for i in range(12)]
    prices[SPIKE_AT - PHASE_START] = spike
    assert period["price_mean"] == pytest.approx(sum(prices) / 1200, abs=1e-4)


@pytest.mark.parametrize("spike", [22.0, 24.0, 35.0, 55.0])
@pytest.mark.parametrize("after", [3, 4, 6, 20])
def test_spike_is_smoothed_wherever_it_lies(spike: float, after: int) -> None:
    """How many intervals follow the spike does not matter, from three on."""
    flat = [20.0 + NOISE[i % 6] for i in range(20)]
    prices = [10.0, 60.0, *flat, spike, *flat[:after]]

    smoothed = _smoothed(prices)

    assert smoothed[22] == pytest.approx(20.0, abs=0.3)


def test_documented_example() -> None:
    """The example of the user documentation: 35 ct between 18 and 20 ct."""
    pattern = [19.0, 18.0, 19.0, 35.0, 20.0, 19.0, 18.0]

    assert _smoothed(_embedded(pattern)) == {PATTERN_START + 3: pytest.approx(18.83, abs=0.01)}


@pytest.mark.parametrize("tail", [0, 20], ids=["end-of-the-data", "middle-of-the-data"])
@pytest.mark.parametrize(
    "pattern",
    [
        pytest.param([20.0] * 4 + [35.0] * 2 + [20.0] * 4, id="two-spikes"),
        pytest.param([20.0] * 4 + [26.0] * 2 + [20.0] * 4, id="two-moderate-spikes"),
        pytest.param([20.0] * 4 + [22.0] * 2 + [20.0] * 4, id="two-small-spikes"),
        pytest.param([20.0] * 4 + [21.0] * 2 + [20.0] * 4, id="two-tiny-spikes"),
        pytest.param([20.0] * 4 + [22.0, 20.0, 22.0] + [20.0] * 4, id="small-spike-every-second-interval"),
        pytest.param([20.0] * 4 + [35.0] * 3 + [20.0] * 4, id="three-spikes"),
        pytest.param([20.0] * 4 + [27.0, 20.0, 27.0] + [20.0] * 4, id="spike-every-second-interval"),
        pytest.param([20.0] * 4 + [27.0, 20.0, 20.0, 27.0] + [20.0] * 4, id="spike-every-third-interval"),
        pytest.param([20.0, 28.0] * 5, id="zigzag"),
        pytest.param([20.0] * 5 + [35.0] * 5, id="large-step"),
        pytest.param([20.0] * 5 + [22.0] * 5, id="small-step"),
        pytest.param([20.0 + 0.5 * i for i in range(10)], id="rising-ramp"),
        pytest.param([25.0 - 0.5 * i for i in range(10)], id="falling-ramp"),
        pytest.param([20.0 + 3.0 * i for i in range(10)], id="steep-ramp"),
    ],
)
def test_no_isolated_spike_is_kept(pattern: list[float], tail: int) -> None:
    """Clusters, zigzag, steps and ramps are real prices, at the end of the data as well."""
    prices = _embedded(pattern)[: PATTERN_START + len(pattern)] + [pattern[-1]] * tail

    assert not _smoothed(prices)


def test_spike_on_a_gentle_slope() -> None:
    """A spike on a slightly rising price is replaced by the mean of its neighbors."""
    pattern = [20.0, 20.3, 19.9, 35.0, 20.4, 20.0, 20.6]

    assert _smoothed(_embedded(pattern))[PATTERN_START + 3] == pytest.approx(20.2, abs=0.01)


@pytest.mark.parametrize("extreme", [5.0, 70.0])
def test_daily_extreme_is_kept(extreme: float) -> None:
    """The daily minimum and maximum are reference prices, however isolated they are."""
    pattern = [20.0, 20.3, 19.9, extreme, 20.1, 19.8, 20.2]

    assert PATTERN_START + 3 not in _smoothed(_embedded(pattern))


@pytest.mark.parametrize("reverse_sort", [None, False, True])
@pytest.mark.parametrize("sign", [1, -1], ids=["minimum", "maximum"])
@pytest.mark.parametrize("extreme", [-5.0, -0.5, 0.0])
def test_daily_extreme_at_or_below_zero_is_kept(extreme: float, sign: int, *, reverse_sort: bool | None) -> None:
    """A negative or zero price that is the minimum or the maximum of its day is never smoothed."""
    prices = [extreme + sign * offset for offset in (30.0, 15.0, 15.2, 14.9, 0.0, 15.1, 14.8, 15.0, 25.0)]

    assert 4 not in _smoothed(prices, reverse_sort=reverse_sort)


@pytest.mark.parametrize(
    ("reverse_sort", "phase", "rest", "expected"),
    [
        pytest.param(False, 5.0, 40.0, [("10:00", "13:00")], id="best-price-keeps-its-minimum"),
        pytest.param(True, 55.0, 30.0, [("10:00", "11:30"), ("11:45", "13:00")], id="peak-price-ends-at-it"),
    ],
)
def test_negative_daily_minimum_in_a_phase(
    *, reverse_sort: bool, phase: float, rest: float, expected: list[tuple[str, str]]
) -> None:
    """A quarter hour at -5 ct, the minimum of the day, counts at its own price."""
    config = TibberPricesPeriodConfig(
        reverse_sort=reverse_sort, flex=0.30, min_distance_from_avg=5.0, min_period_length=60
    )

    result = calculate_periods(
        _day(phase, -5.0, rest), config=config, time=TibberPricesTimeService(DAY + timedelta(hours=9))
    )

    assert [(p["start"].strftime("%H:%M"), p["end"].strftime("%H:%M")) for p in result["periods"]] == expected
    assert not any("period_interval_smoothed_count" in period for period in result["periods"])
    if not reverse_sort:
        assert result["periods"][0]["price_min"] == pytest.approx(-0.05)


@pytest.mark.parametrize("base", [20.0, 100.0, 0.0], ids=["eur", "nok-sek", "free"])
@pytest.mark.parametrize(
    ("deviation", "smoothed"), [(0.01, False), (0.4, False), (-0.4, False), (0.6, True), (-0.6, True)]
)
def test_tiny_deviation_on_flat_prices_is_no_spike(base: float, deviation: float, *, smoothed: bool) -> None:
    """Among equal prices, a difference below half a cent or øre is noise."""
    prices = [base - 10, base + 40, *[base] * 5, base + deviation, *[base] * 5]

    assert (7 in _smoothed(prices)) is smoothed


def test_flat_prices_around_zero() -> None:
    """A spike between free quarter hours is smoothed to zero."""
    pattern = [0.0, 0.0, 0.0, 20.0, 0.0, 0.0, 0.0]

    prices = [-5.0, 60.0, *([30.0, 45.0] * 6), *pattern, 45.0]

    assert _smoothed(prices, reverse_sort=False) == {PATTERN_START + 3: 0.0}
