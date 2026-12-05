"""Period diagnostics are always present, so templates can read them without checking whether they exist."""

import pytest

from custom_components.tibber_prices.binary_sensor.attributes import (
    add_calculation_summary_attributes,
    add_relaxation_attributes,
)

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
