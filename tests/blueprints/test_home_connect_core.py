"""The washer and dishwasher blueprints for Home Connect, against the states and action schema of Core."""

from datetime import timedelta
from pathlib import Path
import re
import shutil
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from homeassistant.components.home_connect.services import SERVICE_START_SELECTED_PROGRAM_SCHEMA
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

BLUEPRINTS = Path(__file__).parents[2] / "custom_components/tibber_prices/blueprints/automation/tibber_prices"
# Window in 4 h. A washer is told when to be finished (plus 3 h 29 min), a dishwasher when to start.
STARTS = {
    "washing_machine_home_connect": {"b_s_h_common_option_finish_in_relative": 26940},
    "dishwasher_home_connect": {"b_s_h_common_option_start_in_relative": 14400},
}
DOOR = "sensor.washer_door"
REMOTE = "binary_sensor.washer_remote_start"
DURATION = "number.washer_finish_in_relative"
OPERATION = "sensor.washer_operation_state"


@pytest.fixture(autouse=True)
async def stop_automations(hass: HomeAssistant):
    """Turn the automations off so that no trigger timer outlives a test."""
    yield
    if hass.services.has_service("automation", "turn_off"):
        await hass.services.async_call("automation", "turn_off", {"entity_id": "all"}, blocking=True)


async def _setup(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    name: str = "washing_machine_home_connect",
    **inputs: str,
) -> tuple[list[dict[str, Any]], list[ServiceCall], list[dict[str, Any]]]:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-12-14T22:00:00+01:00")

    hass.config.config_dir = str(tmp_path)
    target = tmp_path / "blueprints" / "automation" / "tibber_prices"
    target.mkdir(parents=True)
    shutil.copy(BLUEPRINTS / f"{name}.yaml", target)

    entry = MockConfigEntry(domain="tibber_prices", title="tibber_prices")
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create("sensor", "tibber_prices", "price", config_entry=entry)

    starts: list[dict[str, Any]] = []
    searches: list[dict[str, Any]] = []

    async def find_cheapest_block(call: ServiceCall) -> dict[str, Any]:
        searches.append(dict(call.data))
        start = dt_util.now() + timedelta(hours=4)
        return {
            "window_found": True,
            "price_unit": "ct/kWh",
            "window": {"start": start.isoformat(), "price_mean": 14.2},
        }

    async def start_selected_program(call: ServiceCall) -> None:
        starts.append(dict(call.data))

    hass.services.async_register(
        "tibber_prices", "find_cheapest_block", find_cheapest_block, supports_response=SupportsResponse.OPTIONAL
    )
    hass.services.async_register(
        "home_connect", "start_selected_program", start_selected_program, schema=SERVICE_START_SELECTED_PROGRAM_SCHEMA
    )
    messages = async_mock_service(hass, "notify", "phone")

    hass.states.async_set(DOOR, "open")
    hass.states.async_set(REMOTE, "off")
    hass.states.async_set(OPERATION, "ready")
    hass.states.async_set(DURATION, "12540", {"unit_of_measurement": "s"})

    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "alias": "Appliance",
                "use_blueprint": {
                    "path": f"tibber_prices/{name}.yaml",
                    "input": {
                        "appliance_device": "device-1",
                        "door_sensor": DOOR,
                        "remote_start_sensor": REMOTE,
                        "operation_state_entity": OPERATION,
                        "notify_service": "notify.phone",
                    }
                    | ({"estimated_duration_entity": DURATION} if name.startswith("washing") else {})
                    | inputs,
                },
            }
        },
    )
    await hass.async_block_till_done()
    return starts, messages, searches


async def _set(hass: HomeAssistant, entity_id: str, state: str) -> None:
    hass.states.async_set(entity_id, state)
    await hass.async_block_till_done()


@pytest.mark.parametrize("name", STARTS)
@pytest.mark.parametrize("door_first", [True, False])
async def test_program_starts_with_finish_time(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, door_first: bool, name: str
) -> None:
    """Either order of door and remote start sends the selected program once."""
    starts, _, _ = await _setup(hass, tmp_path, freezer, name)
    steps = [(DOOR, "closed"), (REMOTE, "on")]

    for entity_id, state in steps if door_first else reversed(steps):
        await _set(hass, entity_id, state)

    assert starts == [{"device_id": "device-1"} | STARTS[name]]


async def test_unlocking_after_a_program_starts_nothing(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Only a door that was open counts as closed by someone."""
    starts, messages, _ = await _setup(hass, tmp_path, freezer)
    await _set(hass, DOOR, "locked")
    await _set(hass, REMOTE, "on")
    starts.clear()
    messages.clear()

    await _set(hass, OPERATION, "finished")
    await _set(hass, DOOR, "closed")

    assert starts == []
    assert messages == []


async def test_running_appliance_is_left_alone(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Core reports lowercase states, and only ready or inactive may be started."""
    starts, messages, _ = await _setup(hass, tmp_path, freezer)
    await _set(hass, OPERATION, "run")

    await _set(hass, DOOR, "closed")
    await _set(hass, REMOTE, "on")

    assert starts == []
    assert "State: run" in messages[-1].data["message"]


@pytest.mark.parametrize("path", sorted(BLUEPRINTS.glob("*.yaml")), ids=lambda path: path.stem)
def test_stored_window_start_is_parsed_before_use(path: Path) -> None:
    """A variable holding a time is text in the next step, so arithmetic on it raises."""
    unparsed = re.findall(r"\b\w*_window_start(?: [+-] |\s*\|\s*as_local)", path.read_text())

    assert unparsed == []


@pytest.mark.parametrize("name", STARTS)
async def test_helpers_replace_the_fixed_deadline_and_duration(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, name: str
) -> None:
    """Values set on a dashboard win over the ones in the automation."""
    hass.states.async_set("input_datetime.finish_by", "05:30:00")
    hass.states.async_set("input_number.duration", "90.0")
    _, _, searches = await _setup(
        hass,
        tmp_path,
        freezer,
        name,
        must_finish_by_override="input_datetime.finish_by",
        duration_override="input_number.duration",
    )
    await _set(hass, DURATION, "unknown")

    await _set(hass, DOOR, "closed")
    await _set(hass, REMOTE, "on")

    assert searches[-1]["must_finish_by"].startswith("2026-12-15T05:30:00")
    assert searches[-1]["duration"] == "01:30:00"
