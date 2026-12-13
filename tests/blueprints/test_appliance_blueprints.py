"""The Home Connect, Home Connect Alt and smart plug appliance blueprints in a real Home Assistant."""

from collections.abc import AsyncGenerator
from datetime import timedelta
from pathlib import Path
import shutil
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed, async_mock_service

from homeassistant.components.home_connect.services import SERVICE_START_SELECTED_PROGRAM_SCHEMA
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml_dict

BLUEPRINTS = Path(__file__).parents[2] / "custom_components/tibber_prices/blueprints/automation/tibber_prices"
FAMILY = ("home_connect_local", "home_connect_alt", "home_connect", "smart_plug")
DOOR = "binary_sensor.door"
CORE_DOOR = "sensor.door"
REMOTE = "binary_sensor.remote_start"
CONNECTION = "binary_sensor.connection"
OPERATION = "sensor.operation_state"
RUNTIME = "sensor.runtime"
PROGRAM = "select.programs"
MEMORY = "input_text.memory"
PLUG = "switch.plug"
POWER = "sensor.plug_power"
ALT = "BSH.Common.EnumType.OperationState."


@pytest.fixture(autouse=True)
async def stop_automation(hass: HomeAssistant) -> AsyncGenerator[None]:
    """Cancel the pending "for" timers of the triggers when a test ends."""
    yield
    if hass.services.has_service("automation", "turn_off"):
        await hass.services.async_call("automation", "turn_off", {"entity_id": "all"}, blocking=True)


class Home:
    """The faked surroundings of one appliance and everything the automation did to them."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
        """Remember the fixtures."""
        self.hass = hass
        self.freezer = freezer
        self.searches: list[dict[str, Any]] = []
        self.starts: list[dict[str, Any]] = []
        self.messages: list[ServiceCall] = []
        self.window_in: timedelta | None = timedelta(hours=4, minutes=30)
        self.device_id = ""

    async def set(self, entity_id: str, state: str, attributes: dict[str, Any] | None = None) -> None:
        """Set a state and let the automation run."""
        self.hass.states.async_set(entity_id, state, attributes)
        await self.hass.async_block_till_done()

    async def wait(self, seconds: int) -> None:
        """Let time pass."""
        self.freezer.tick(timedelta(seconds=seconds))
        async_fire_time_changed(self.hass)
        await self.hass.async_block_till_done(wait_background_tasks=True)

    async def press(self, button: str, target: str) -> None:
        """Tap a button of a notification."""
        self.hass.bus.async_fire("mobile_app_notification_action", {"action": f"TP_{button}_{target}"})
        await self.hass.async_block_till_done()

    @property
    def message(self) -> str:
        """Return the text of the latest notification."""
        return self.messages[-1].data["message"]

    @property
    def title(self) -> str:
        """Return the title of the latest notification."""
        return self.messages[-1].data["title"]


def _device(hass: HomeAssistant, domain: str, name: str) -> str:
    entry = MockConfigEntry(domain=domain)
    entry.add_to_hass(hass)
    return (
        dr.async_get(hass)
        .async_get_or_create(config_entry_id=entry.entry_id, identifiers={(domain, name)}, name=name)
        .id
    )


async def _setup(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    blueprint: str,
    inputs: dict[str, object],
) -> Home:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-12-14T22:00:00+01:00")
    home = Home(hass, freezer)

    hass.config.config_dir = str(tmp_path)
    target = tmp_path / "blueprints" / "automation" / "tibber_prices"
    target.mkdir(parents=True)
    shutil.copy(BLUEPRINTS / f"appliance_{blueprint}.yaml", target)

    async def find_cheapest_block(call: ServiceCall) -> dict[str, Any]:
        home.searches.append(dict(call.data))
        if home.window_in is None:
            return {"success": True, "window_found": False, "window": None}
        start = dt_util.now() + home.window_in
        return {
            "success": True,
            "window_found": True,
            "price_unit": "ct/kWh",
            "window": {"start": start.isoformat(), "price_mean": 14.25},
            "price_comparison": {"start_now": {"price_mean": 24.25, "savings_percent": 41.2}},
        }

    hass.services.async_register(
        "tibber_prices", "find_cheapest_block", find_cheapest_block, supports_response=SupportsResponse.OPTIONAL
    )

    home.device_id = _device(hass, "home_connect", "Appliance")
    phone_id = _device(hass, "mobile_app", "Phone")
    home.messages = async_mock_service(hass, "notify", "mobile_app_phone")

    assert await async_setup_component(hass, "input_text", {"input_text": {"memory": {"max": 255}}})
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "alias": "Appliance",
                "use_blueprint": {
                    "path": f"tibber_prices/appliance_{blueprint}.yaml",
                    "input": {
                        "notify_devices": [phone_id],
                        **{key: home.device_id if value == "DEVICE" else value for key, value in inputs.items()},
                    },
                },
            }
        },
    )
    await hass.async_block_till_done()
    assert hass.states.get("automation.appliance").state == "on"
    return home


ALT_INPUTS: dict[str, object] = {
    "appliance_type": "dishwasher",
    "appliance_device": "DEVICE",
    "connection_sensor": CONNECTION,
    "door_sensor": DOOR,
    "remote_start_sensor": REMOTE,
    "program_entity": PROGRAM,
    "operation_state_sensor": OPERATION,
    "runtime_sensor": RUNTIME,
}


async def test_home_connect_alt_sends_program_and_delay(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Alt reports raw keys and "h:mm", and takes the delay as a program option."""
    hass.states.async_set(CONNECTION, "on")
    hass.states.async_set(DOOR, "on")
    hass.states.async_set(REMOTE, "off")
    hass.states.async_set(OPERATION, f"{ALT}Ready")
    hass.states.async_set(RUNTIME, "2:25")
    hass.states.async_set(PROGRAM, "Dishcare.Dishwasher.Program.Eco50")
    home = await _setup(hass, tmp_path, freezer, "home_connect_alt", ALT_INPUTS)

    async def start_program(call: ServiceCall) -> None:
        home.starts.append(dict(call.data))
        hass.states.async_set(OPERATION, f"{ALT}DelayedStart")

    hass.services.async_register("home_connect_alt", "start_program", start_program)

    await home.set(REMOTE, "on")
    await home.set(DOOR, "off")
    await home.wait(4)

    assert home.starts == [
        {
            "device_id": home.device_id,
            "program_key": "Dishcare.Dishwasher.Program.Eco50",
            "options": [{"key": "BSH.Common.Option.StartInRelative", "value": 16200}],
        }
    ]
    assert home.searches[-1]["duration"] == "02:30:00"
    assert home.title == "🍽️ Dishwasher: start scheduled"

    await home.set(OPERATION, f"{ALT}Run")
    await home.set(OPERATION, f"{ALT}Finished")

    assert home.title == "🍽️ Dishwasher: Finished"


@pytest.mark.parametrize(
    ("appliance_type", "runtime", "expected"),
    [
        # The washer is told when to be finished, the dishwasher when to start.
        ("washing_machine", RUNTIME, {"b_s_h_common_option_finish_in_relative": 28740}),
        ("dishwasher", [], {"b_s_h_common_option_start_in_relative": 16200}),
    ],
)
async def test_home_connect_starts_when_the_door_closes(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    appliance_type: str,
    runtime: str | list[str],
    expected: dict[str, int],
) -> None:
    """The door of Core is a sensor, and the action has its own schema."""
    hass.states.async_set(CONNECTION, "on")
    hass.states.async_set(CORE_DOOR, "open")
    hass.states.async_set(REMOTE, "off")
    hass.states.async_set(OPERATION, "ready")
    hass.states.async_set(RUNTIME, "12540", {"unit_of_measurement": "s"})
    home = await _setup(
        hass,
        tmp_path,
        freezer,
        "home_connect",
        {
            "appliance_type": appliance_type,
            "appliance_device": "DEVICE",
            "connection_sensor": CONNECTION,
            "door_sensor": CORE_DOOR,
            "remote_start_sensor": REMOTE,
            "operation_state_sensor": OPERATION,
            "runtime_sensor": runtime,
        },
    )

    async def start_selected_program(call: ServiceCall) -> None:
        home.starts.append(dict(call.data))
        hass.states.async_set(OPERATION, "delayedstart")

    hass.services.async_register(
        "home_connect", "start_selected_program", start_selected_program, schema=SERVICE_START_SELECTED_PROGRAM_SCHEMA
    )

    await home.set(REMOTE, "on")
    await home.set(CORE_DOOR, "closed")
    await home.wait(4)

    assert home.starts == [{"device_id": home.device_id, **expected}]


async def _setup_plug(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, **inputs: object
) -> tuple[Home, list[ServiceCall]]:
    switched: list[ServiceCall] = []

    async def turn_on(call: ServiceCall) -> None:
        switched.append(call)
        hass.states.async_set(PLUG, "on")

    hass.services.async_register("switch", "turn_on", turn_on)
    hass.states.async_set(PLUG, "off")
    hass.states.async_set("input_button.plan", "2026-12-14T08:00:00+00:00")
    home = await _setup(
        hass,
        tmp_path,
        freezer,
        "smart_plug",
        {
            "appliance_type": "washing_machine",
            "appliance_switch": PLUG,
            "memory_helper": MEMORY,
            "plan_button": "input_button.plan",
            **inputs,
        },
    )
    return home, switched


async def test_smart_plug_plans_switches_on_and_reports_the_end(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The plug is switched on at the planned time and the run ends when no power is drawn."""
    hass.states.async_set(POWER, "0", {"unit_of_measurement": "W"})
    home, switched = await _setup_plug(hass, tmp_path, freezer, power_sensor=POWER)

    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")

    assert home.searches[-1]["must_finish_by"].startswith("2026-12-15T07:00:00")
    assert home.searches[-1]["search_start"].startswith("2026-12-14T22:00:00")
    assert home.title == "🧺 Washing machine: start scheduled"
    assert home.message.startswith("Finished around 04:30, starts about 02:30.")

    await home.wait(16201)
    assert len(switched) == 1
    assert home.title == "🧺 Washing machine: started"

    # A pause in the first half of the program is not the end.
    await home.set(POWER, "2000", {"unit_of_measurement": "W"})
    await home.set(POWER, "1", {"unit_of_measurement": "W"})
    await home.wait(901)
    assert home.title == "🧺 Washing machine: started"

    await home.set(POWER, "2000", {"unit_of_measurement": "W"})
    await home.wait(3600)
    await home.set(POWER, "1", {"unit_of_measurement": "W"})
    await home.wait(901)

    assert home.title == "Washing machine finished"
    assert [action["title"] for action in home.messages[-1].data["data"]["actions"]][-1] == "Emptied"

    await home.wait(600)
    await home.press("EMPTIED", PLUG)

    assert home.title == "Washing machine emptied"


async def test_smart_plug_without_a_window_switches_on_right_away(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The reason stays in the message, and the run ends after the program duration."""
    home, switched = await _setup_plug(hass, tmp_path, freezer)
    home.window_in = None

    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")
    await home.wait(1)

    assert len(switched) == 1
    assert "before the deadline at 07:00" in home.message

    await home.wait(7200)

    assert home.title == "Washing machine finished"


async def test_shared_texts_are_identical_in_every_appliance_blueprint() -> None:
    """One wording for all integrations; only the smart plug has two texts of its own."""
    texts = {name: load_yaml_dict(str(BLUEPRINTS / f"appliance_{name}.yaml"))["variables"]["texts"] for name in FAMILY}
    local = texts["home_connect_local"]

    for name, blueprint in texts.items():
        extra = {"plug_check", "emptied_button"} if name == "smart_plug" else set()
        assert set(blueprint) == set(local), name
        for language, strings in blueprint.items():
            assert set(strings) == set(local[language]) | extra, (name, language)
            assert {key: strings[key] for key in local[language]} == local[language], (name, language)
