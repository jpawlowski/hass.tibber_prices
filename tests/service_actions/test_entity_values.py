"""A value an entity says has the limits of a value written into the call."""

from typing import Any

import probatio
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.const import DOMAIN
from custom_components.tibber_prices.service_actions import (
    find_cheapest_block,
    find_cheapest_hours,
    find_cheapest_schedule,
    get_price,
    plan_charging,
)
from custom_components.tibber_prices.service_actions.get_chartdata import _CHARTDATA_ENTITY_PARAMS
from custom_components.tibber_prices.utils.chart_data import CHARTDATA_SERVICE_SCHEMA
from custom_components.tibber_prices.utils.entity_resolver import accepts_entity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

CHARGING: dict[str, Any] = {
    "battery_capacity_kwh": 10,
    "current_soc_percent": 10,
    "target_soc_percent": 80,
    "max_charge_power_w": 3000,
}
BASE: dict[str, dict[str, Any]] = {
    "find_cheapest_block": {"duration": "01:00:00"},
    "find_most_expensive_block": {"duration": "01:00:00"},
    "find_cheapest_hours": {"duration": "02:00:00"},
    "find_most_expensive_hours": {"duration": "02:00:00"},
    "find_cheapest_schedule": {"tasks": [{"name": "a", "duration": "01:00:00"}]},
    "plan_charging": CHARGING,
    "get_chartdata": {},
}


async def _call(hass: HomeAssistant, action: str, data: dict[str, Any]) -> None:
    await hass.services.async_call(DOMAIN, action, data, blocking=True, return_response=True)


@pytest.mark.integration
@pytest.mark.parametrize(
    ("action", "field", "state"),
    [
        ("find_cheapest_block", "duration", "0"),
        ("find_cheapest_block", "duration", "-60"),
        ("find_cheapest_block", "duration", "100000"),
        ("find_most_expensive_block", "duration", "0"),
        ("find_cheapest_block", "search_start_day_offset", "-30"),
        ("find_cheapest_block", "search_end_day_offset", "30"),
        ("find_cheapest_block", "search_start_offset_minutes", "-999999999999"),
        ("find_cheapest_block", "search_end_offset_minutes", "999999999999"),
        ("find_cheapest_block", "min_distance_from_avg", "500"),
        ("find_cheapest_block", "duration_flexibility_minutes", "-30"),
        ("find_cheapest_block", "energy_kwh", "0"),
        ("find_cheapest_hours", "duration", "6000"),
        ("find_most_expensive_hours", "duration", "0"),
        ("find_cheapest_hours", "min_segment_duration", "-60"),
        ("find_cheapest_hours", "min_segment_duration", "600"),
        ("find_cheapest_schedule", "gap_minutes", "-60"),
        ("find_cheapest_schedule", "duration_flexibility_minutes", "600"),
        ("plan_charging", "battery_capacity_kwh", "0"),
        ("plan_charging", "current_soc_percent", "150"),
        ("plan_charging", "target_soc_percent", "150"),
        ("plan_charging", "max_charge_power_w", "10000000"),
        ("plan_charging", "min_charge_power_w", "-100"),
        ("plan_charging", "grid_import_limit_w", "0"),
        ("plan_charging", "charging_efficiency", "0"),
        ("plan_charging", "charging_efficiency", "nan"),
        ("plan_charging", "discharging_efficiency", "0"),
        ("plan_charging", "max_cycles_per_day", "0"),
        ("plan_charging", "min_charge_duration_minutes", "-15"),
        ("plan_charging", "max_cost_per_kwh", "-1"),
        ("get_chartdata", "round_decimals", "-1"),
    ],
)
async def test_a_value_outside_the_limits_is_named(
    hass: HomeAssistant, init_integration: MockConfigEntry, action: str, field: str, state: str
) -> None:
    hass.states.async_set("sensor.value", state)

    with pytest.raises(ServiceValidationError) as raised:
        await _call(hass, action, {**BASE[action], field: "sensor.value"})

    assert raised.value.translation_key == "value_out_of_range"
    placeholders = raised.value.translation_placeholders
    assert placeholders
    assert placeholders["field"] == field
    assert placeholders["entity_id"] == "sensor.value"
    assert placeholders.keys() >= {"value", "minimum", "maximum"}


@pytest.mark.integration
@pytest.mark.parametrize("state", ["0", "-60", "100000"])
async def test_the_duration_of_a_task_is_checked(
    hass: HomeAssistant, init_integration: MockConfigEntry, state: str
) -> None:
    hass.states.async_set("sensor.value", state)

    with pytest.raises(ServiceValidationError) as raised:
        await _call(hass, "find_cheapest_schedule", {"tasks": [{"name": "a", "duration": "sensor.value"}]})

    assert raised.value.translation_placeholders == {
        "field": "tasks[0].duration",
        "entity_id": "sensor.value",
        "value": f"{state} min",
        "minimum": "1 min",
        "maximum": "720 min",
    }


@pytest.mark.integration
async def test_a_limit_without_a_maximum_names_the_minimum(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    hass.states.async_set("sensor.value", "-1")
    data = {name: value for name, value in CHARGING.items() if name != "current_soc_percent"}

    with pytest.raises(ServiceValidationError) as raised:
        await _call(hass, "plan_charging", {**data, "current_soc_kwh": "sensor.value"})

    assert raised.value.translation_key == "value_below_minimum"


@pytest.mark.integration
@pytest.mark.parametrize(
    ("field", "state"),
    [("duration", "inf"), ("search_end_day_offset", "inf"), ("duration", "1e20")],
)
async def test_a_value_too_big_to_convert_is_refused(
    hass: HomeAssistant, init_integration: MockConfigEntry, field: str, state: str
) -> None:
    hass.states.async_set("sensor.value", state)

    with pytest.raises(ServiceValidationError) as raised:
        await _call(hass, "find_cheapest_block", {"duration": "01:00:00", field: "sensor.value"})

    assert raised.value.translation_key == "entity_value_conversion_failed"


@pytest.mark.parametrize(
    ("schema", "params"),
    [
        (find_cheapest_block.FIND_CHEAPEST_BLOCK_SERVICE_SCHEMA, find_cheapest_block.COMMON_BLOCK_ENTITY_PARAMS),
        (find_cheapest_hours.FIND_CHEAPEST_HOURS_SERVICE_SCHEMA, find_cheapest_hours._HOURS_ENTITY_PARAMS),  # noqa: SLF001
        (find_cheapest_schedule.FIND_CHEAPEST_SCHEDULE_SERVICE_SCHEMA, find_cheapest_schedule._SCHEDULE_ENTITY_PARAMS),  # noqa: SLF001
        (get_price.GET_PRICE_SERVICE_SCHEMA, get_price._PRICE_ENTITY_PARAMS),  # noqa: SLF001
        (plan_charging.PLAN_CHARGING_SERVICE_SCHEMA, plan_charging._CHARGING_ENTITY_PARAMS),  # noqa: SLF001
        (CHARTDATA_SERVICE_SCHEMA, _CHARTDATA_ENTITY_PARAMS),
    ],
)
def test_every_field_that_takes_an_entity_is_resolved(schema: probatio.Schema, params: dict[str, type]) -> None:
    """A field left out would reach the code as the name of the entity, unchecked."""
    fields = {str(marker) for marker, validator in schema.schema.items() if accepts_entity(validator)}

    assert fields == set(params)
