"""Period diagnostics are always present, so templates can read them without checking whether they exist."""

from unittest.mock import Mock

import pytest

from custom_components.tibber_prices.binary_sensor.attributes import (
    add_calculation_summary_attributes,
    add_relaxation_attributes,
    get_price_intervals_attributes,
)
from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
from homeassistant.util import dt as dt_util

RELAXATION_KEYS = (
    "relaxation_active",
    "relaxation_level",
    "relaxation_threshold_original_percent",
    "relaxation_threshold_applied_percent",
)


@pytest.mark.unit
def test_unrelaxed_period_reports_relaxation_as_off() -> None:
    """A period found with the original filters carries the relaxation keys, inactive and empty."""
    attributes: dict = {}

    add_relaxation_attributes(attributes, {"relaxation_level": "stale"})

    assert attributes == dict.fromkeys(RELAXATION_KEYS) | {"relaxation_active": False}


@pytest.mark.unit
def test_relaxed_period_reports_how_it_was_relaxed() -> None:
    """A relaxed period carries the level and both thresholds."""
    attributes: dict = {}

    add_relaxation_attributes(
        attributes,
        {
            "relaxation_active": True,
            "relaxation_level": "price_diff_18.0%+level_any",
            "relaxation_threshold_original_percent": 15.0,
            "relaxation_threshold_applied_percent": 18.0,
        },
    )

    assert attributes == {
        "relaxation_active": True,
        "relaxation_level": "price_diff_18.0%+level_any",
        "relaxation_threshold_original_percent": 15.0,
        "relaxation_threshold_applied_percent": 18.0,
    }


@pytest.mark.unit
def test_calculation_summary_on_an_ordinary_day() -> None:
    """With no flat day and a reached target, the summary still names both, as 0 and false."""
    attributes: dict = {}

    add_calculation_summary_attributes(attributes, {"relaxation": {"min_periods_requested": 2}})

    assert attributes == {"min_periods_configured": 2, "flat_days_detected": 0, "relaxation_incomplete": False}


@pytest.mark.unit
def test_calculation_summary_on_a_day_without_any_period() -> None:
    """A day without a period keeps the summary, which is what explains the empty result."""
    now = dt_util.parse_datetime("2025-11-22T12:00:00+01:00")
    assert now is not None
    yesterday_period = {"start": now.replace(day=21, hour=2), "end": now.replace(day=21, hour=4)}
    metadata = {"relaxation": {"min_periods_requested": 2, "relaxation_incomplete": True}}
    coordinator_data = {"pricePeriods": {"best_price": {"periods": [yesterday_period], "metadata": metadata}}}

    attributes = get_price_intervals_attributes(
        coordinator_data, time=TibberPricesTimeService(reference_time=now), reverse_sort=False, config_entry=Mock()
    )
    assert attributes is not None

    assert attributes["periods"] == []
    assert attributes["min_periods_configured"] == 2
    assert attributes["flat_days_detected"] == 0
    assert attributes["relaxation_incomplete"] is True
