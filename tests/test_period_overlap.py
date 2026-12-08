"""Overlap resolution: relaxed candidates extend existing periods only by close-in-price intervals."""

from datetime import datetime, timedelta
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import pytest
from pytest_homeassistant.common import load_json_array_fixture

from custom_components.tibber_prices.coordinator.period_handlers import TibberPricesPeriodConfig, relaxation
from custom_components.tibber_prices.coordinator.period_handlers.period_overlap import (
    merge_adjacent_periods,
    resolve_period_overlaps,
)
from custom_components.tibber_prices.coordinator.period_handlers.relaxation import calculate_periods_with_relaxation
from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService

TZ = ZoneInfo("Europe/Berlin")
DAY = datetime(2026, 11, 7, tzinfo=TZ)
CONFIG = TibberPricesPeriodConfig(
    reverse_sort=True,
    flex=0.20,
    min_distance_from_avg=5.0,
    min_period_length=30,
    threshold_low=-10.0,
    threshold_high=10.0,
)
TIME = TibberPricesTimeService(reference_time=DAY.replace(hour=12))
RELAXED = {
    "relaxation_active": True,
    "relaxation_level": "flex=50.0% +level_any",
    "relaxation_threshold_original_percent": -20.0,
    "relaxation_threshold_applied_percent": -50.0,
}


def _at(hour: int, minute: int = 0) -> datetime:
    return DAY.replace(hour=hour, minute=minute)


def _plateau_day() -> list[dict]:
    """A flat day with an evening plateau: 17:00-18:00 at 40.4, 18:00-19:45 at 40.0, then a 36.0 shoulder."""
    prices = {(17, m): 40.4 for m in (0, 15, 30, 45)}
    prices |= {(h, m): 40.0 for h in (18, 19) for m in (0, 15, 30, 45)}
    prices[19, 45] = 36.0
    return [
        {
            "startsAt": _at(h, m),
            "total": prices.get((h, m), 20.0),
            "level": "NORMAL",
            "difference": 0.0,
            "rating_level": "NORMAL",
        }
        for h in range(24)
        for m in (0, 15, 30, 45)
    ]


def _period(start: datetime, end: datetime, **attributes: object) -> dict:
    return {
        "start": start,
        "end": end,
        "period_interval_count": (end - start) // timedelta(minutes=15),
        "price_min": 40.0,
        "price_max": 40.4,
        "price_mean": 40.2,
        **attributes,
    }


def _spans(periods: list[dict]) -> list[tuple[str, str]]:
    return [(period["start"].strftime("%H:%M"), period["end"].strftime("%H:%M")) for period in periods]


def _resolve(existing: list[dict], candidate: dict) -> list[dict]:
    return resolve_period_overlaps(existing, [candidate], all_prices=_plateau_day(), config=CONFIG, time=TIME)


@pytest.mark.unit
@pytest.mark.parametrize(
    "candidate",
    [
        pytest.param(_period(_at(17, 30), _at(20), **RELAXED), id="partly-overlapping"),
        pytest.param(_period(_at(16, 45), _at(20), **RELAXED), id="containing"),
        pytest.param(_period(_at(18), _at(20), **RELAXED), id="adjacent"),
    ],
)
def test_candidate_extends_the_period_however_it_is_cut(candidate: dict) -> None:
    """The period grows into the plateau and stops at the shoulder, whichever way the candidate overlaps."""
    periods = _resolve([_period(_at(17), _at(18))], candidate)

    assert _spans(periods) == [("17:00", "19:45")]


@pytest.mark.unit
def test_best_price_candidate_extends_the_period_into_the_valley() -> None:
    """For best price the reach lies above the period mean: the period grows over the valley and stops at its rim."""
    valley = [price_data | {"total": 60.0 - price_data["total"]} for price_data in _plateau_day()]
    periods = resolve_period_overlaps(
        [_period(_at(17), _at(18))],
        [_period(_at(17, 30), _at(20), **RELAXED)],
        all_prices=valley,
        config=CONFIG._replace(reverse_sort=False),
        time=TIME,
    )

    assert _spans(periods) == [("17:00", "19:45")]


@pytest.mark.unit
def test_extension_keeps_one_interval_to_the_neighbour() -> None:
    """Relaxation looks for more periods, so it never joins two of them."""
    existing = [_period(_at(17), _at(18)), _period(_at(19), _at(19, 45))]

    periods = _resolve(existing, _period(_at(17, 30), _at(19, 15), **RELAXED))

    assert _spans(periods) == [("17:00", "18:45"), ("19:00", "19:45")]


@pytest.mark.unit
def test_candidate_far_from_the_period_mean_adds_nothing() -> None:
    """A candidate reaching only into the shoulder and the flat day leaves the period as it is."""
    periods = _resolve([_period(_at(17), _at(19, 45))], _period(_at(19), _at(21), **RELAXED))

    assert _spans(periods) == [("17:00", "19:45")]
    assert "relaxation_active" not in periods[0]


@pytest.mark.unit
def test_candidate_without_overlap_becomes_a_period() -> None:
    """Relaxation still adds periods elsewhere on the day."""
    periods = _resolve([_period(_at(17), _at(18))], _period(_at(8), _at(9), **RELAXED))

    assert _spans(periods) == [("08:00", "09:00"), ("17:00", "18:00")]


@pytest.mark.unit
@pytest.mark.parametrize(
    ("relaxed_end", "expected_relaxed"),
    [
        pytest.param(_at(18, 15), False, id="one-relaxed-interval"),
        pytest.param(_at(19, 45), True, id="relaxed-majority"),
    ],
)
def test_merged_period_takes_the_relaxation_of_its_larger_part(relaxed_end: datetime, expected_relaxed: bool) -> None:
    """A period found at the configured flex stays unrelaxed when relaxation only added a little to it."""
    periods = _resolve([_period(_at(17), _at(18))], _period(_at(17), relaxed_end, **RELAXED))

    assert periods[0].get("relaxation_active", False) is expected_relaxed
    assert ("relaxation_level" in periods[0]) is expected_relaxed


@pytest.mark.unit
@pytest.mark.parametrize(
    ("relaxed_count", "expected_level"),
    [pytest.param(2, None, id="smaller"), pytest.param(6, "flex=50.0% +level_any", id="larger")],
)
def test_summary_merge_takes_the_relaxation_of_its_larger_part(relaxed_count: int, expected_level: str | None) -> None:
    """Without raw intervals the merge follows the same rule, and the gap counters add up."""
    existing = _period(_at(17), _at(18), period_interval_flex_gap_count=1)
    relaxed = _period(_at(18), _at(19), **RELAXED, period_interval_flex_gap_count=2) | {
        "period_interval_count": relaxed_count
    }

    merged = merge_adjacent_periods(existing, relaxed)

    assert merged.get("relaxation_level") == expected_level
    assert merged["period_interval_flex_gap_count"] == 3


@pytest.mark.unit
def test_raw_merge_recomputes_the_statistics() -> None:
    """With raw intervals the merged period's statistics come from the interval union."""
    merge_context_prices = _plateau_day()
    periods = resolve_period_overlaps(
        [_period(_at(17), _at(18))],
        [_period(_at(17, 30), _at(20), **RELAXED)],
        all_prices=merge_context_prices,
        config=CONFIG,
        time=TIME,
    )

    merged = periods[0]
    assert merged["period_interval_count"] == 11
    assert merged["price_max"] == 40.4
    assert merged["price_min"] == 40.0
    assert "merged_from" in merged


def _recorded_peak_periods(day: str) -> list[tuple[str, str, str | None]]:
    """Peak price periods of a recorded German day, with flex 20 %, two periods wanted and shape extension on."""
    start = datetime.fromisoformat(day).replace(tzinfo=TZ)
    prices = [
        {"startsAt": start + timedelta(minutes=15 * i), "total": price / 100, "level": level}
        for i, (price, level) in enumerate(load_json_array_fixture(f"prices_{day.replace('-', '_')}_levels.json"))
    ]
    config = TibberPricesPeriodConfig(
        reverse_sort=True,
        flex=0.20,
        min_distance_from_avg=5.0,
        min_period_length=30,
        level_filter="expensive",
        gap_count=1,
        extend_to_extreme=True,
        max_extension_intervals=3,
        geometric_extra_flex=0.05,
    )
    result = calculate_periods_with_relaxation(
        prices,
        config=config,
        enable_relaxation=True,
        min_periods=2,
        max_relaxation_attempts=11,
        should_show_callback=lambda _: True,
        time=TibberPricesTimeService(start.replace(hour=16)),
        config_entry=Mock(),
    )
    return [
        (period["start"].strftime("%H:%M"), period["end"].strftime("%H:%M"), period.get("relaxation_level"))
        for period in result["periods"]
    ]


@pytest.mark.unit
def test_recorded_plateau_grows_by_relaxation() -> None:
    """Regression for 2026-11-07 (#368): the candidate containing 17:30-18:30 extends it over the plateau."""
    assert _recorded_peak_periods("2026-11-07")[-1][:2] == ("17:30", "20:15")


@pytest.mark.unit
def test_recorded_period_keeps_its_baseline_character() -> None:
    """Regression for 2026-11-27 (#367): one interval added at 50 % flex no longer marks the whole period relaxed."""
    assert _recorded_peak_periods("2026-11-27") == [("07:15", "10:00", None)]


NEXT_DAY_PERIOD = _period(_at(0) + timedelta(days=1), _at(1) + timedelta(days=1))
TOUCHING_NEXT_DAY = _period(_at(23, 30), _at(0) + timedelta(days=1))
OWN_PERIOD = _period(_at(10), _at(10, 30))


def _duration_fallback(candidates: list[dict]) -> list[tuple[str, str]] | None:
    prices = _plateau_day()
    with patch.object(relaxation, "calculate_periods", return_value={"periods": candidates}):
        result, _metadata = relaxation._try_min_duration_fallback(  # noqa: SLF001 - Fallback under test
            config=CONFIG._replace(min_period_length=60),
            existing_periods=[NEXT_DAY_PERIOD],
            all_prices=prices,
            prices_by_day={DAY.date(): prices},
            time=TIME,
        )
    return _spans(result["periods"]) if result else None


@pytest.mark.unit
def test_duration_fallback_ignores_a_candidate_touching_the_next_day() -> None:
    """A candidate that would only extend the neighbouring day's period leaves the empty day without one."""
    assert _duration_fallback([TOUCHING_NEXT_DAY]) is None


@pytest.mark.unit
def test_duration_fallback_keeps_the_day_s_own_period() -> None:
    """The empty day gets its own fallback period; the touching candidate is dropped."""
    assert _duration_fallback([TOUCHING_NEXT_DAY, OWN_PERIOD]) == [("10:00", "10:30"), ("00:00", "01:00")]
