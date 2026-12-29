"""The minute attributes of the best/peak price and price phase timing sensors."""

from datetime import datetime
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService
from custom_components.tibber_prices.sensor.attributes import build_sensor_attributes
from custom_components.tibber_prices.sensor.definitions import ENTITY_DESCRIPTIONS
from homeassistant.const import UnitOfTime

NOW = datetime(2026, 11, 24, 14, 10, 40, tzinfo=ZoneInfo("Europe/Berlin"))

MINUTE_ATTRIBUTES = {
    "best_price_period_duration": "period_duration_minutes",
    "peak_price_period_duration": "period_duration_minutes",
    "best_price_remaining_minutes": "remaining_minutes",
    "peak_price_remaining_minutes": "remaining_minutes",
    "best_price_next_in_minutes": "next_in_minutes",
    "peak_price_next_in_minutes": "next_in_minutes",
    "current_price_phase_duration": "phase_duration_minutes",
    "current_price_phase_remaining_minutes": "remaining_minutes",
    "next_rising_phase_in_minutes": "next_in_minutes",
    "next_falling_phase_in_minutes": "next_in_minutes",
    "next_flat_phase_in_minutes": "next_in_minutes",
}


def _attributes(key: str, native_value: Any) -> dict[str, Any]:
    """Return what the sensor's attribute builder adds for a native value."""
    coordinator = SimpleNamespace(time=TibberPricesTimeService(reference_time=NOW), data={"priceInfo": []})
    attributes = build_sensor_attributes(
        key,
        coordinator,  # type: ignore[arg-type]
        native_value,
        {},
        config_entry=SimpleNamespace(options={}),  # type: ignore[arg-type]
    )
    return attributes or {}


@pytest.mark.unit
@pytest.mark.parametrize(("key", "attribute"), MINUTE_ATTRIBUTES.items())
@pytest.mark.parametrize(
    ("native_value", "expected"),
    [(30, 30), (90.0, 90), (44.4, 44), (44.6, 45), (0, 0)],
)
def test_minute_attribute_equals_the_native_minutes(
    key: str, attribute: str, native_value: float, expected: int
) -> None:
    """The attribute repeats the native value, which is in minutes, as a whole number."""
    value = _attributes(key, native_value).get(attribute)

    assert value == expected
    assert isinstance(value, int)


@pytest.mark.unit
@pytest.mark.parametrize(("key", "attribute"), MINUTE_ATTRIBUTES.items())
def test_minute_attribute_is_left_out_without_a_value(key: str, attribute: str) -> None:
    """An unknown state has no minute attribute, only the timestamp."""
    attributes = _attributes(key, None)

    assert attribute not in attributes
    assert "timestamp" in attributes


@pytest.mark.unit
def test_sensors_with_a_minute_attribute_are_native_in_minutes() -> None:
    """The attributes copy the native value, so a sensor with another native unit would report wrong minutes."""
    units = {d.key: d.native_unit_of_measurement for d in ENTITY_DESCRIPTIONS if d.key in MINUTE_ATTRIBUTES}

    assert units == dict.fromkeys(MINUTE_ATTRIBUTES, UnitOfTime.MINUTES)


@pytest.mark.unit
@pytest.mark.parametrize("key", ["best_price_period_duration", "peak_price_period_duration"])
def test_period_duration_timestamp_stays_on_the_quarter_hour(key: str) -> None:
    """A period's length only changes with an interval, so its timestamp is the interval's start."""
    assert _attributes(key, 90.0)["timestamp"] == NOW.replace(minute=0, second=0)
