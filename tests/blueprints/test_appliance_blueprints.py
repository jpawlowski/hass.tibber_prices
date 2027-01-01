"""The Home Connect, Home Connect Alt and smart plug appliance blueprints in a real Home Assistant."""

import asyncio
from collections.abc import AsyncGenerator, Callable
from datetime import datetime, timedelta
from pathlib import Path
import re
import shutil
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed, async_mock_service

from homeassistant.components.home_connect.services import SERVICE_START_SELECTED_PROGRAM_SCHEMA
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.template import Template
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


async def tick_through(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: int, *, step: int = 5, fire_all: bool = True
) -> None:
    """Let time pass while a script itself waits for the clock."""
    # async_block_till_done() would wait for the script, which waits for the clock.
    for _ in range(seconds // step):
        freezer.tick(timedelta(seconds=step))
        async_fire_time_changed(hass, fire_all=fire_all)
        for _ in range(100):
            await asyncio.sleep(0)
            # Nothing is left to run at this moment; the remaining rounds would only cost time.
            if not hass.loop._ready:  # noqa: SLF001 - asyncio has no public way to ask
                break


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
        self.late_price: float | None = None
        # The price of a quarter hour, for tests that need a shape.
        self.price_at: Callable[[datetime], float] | None = None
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
    *,
    memory_max: int = 255,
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
        start, price = dt_util.now() + home.window_in, 14.25
        if home.late_price is not None and "search_start" in call.data:
            start, price = dt_util.parse_datetime(call.data["search_start"]), home.late_price
        if home.price_at and "search_start" in call.data:
            start = dt_util.parse_datetime(call.data["search_start"])
        hours, minutes, _ = str(call.data["duration"]).split(":")
        count = len(call.data.get("power_profile", [])) or int(hours) * 4 + int(minutes) // 15
        quarters = [start + timedelta(minutes=15 * index) for index in range(count)]
        costs = [home.price_at(quarter) if home.price_at else price for quarter in quarters]
        if home.price_at:
            price = sum(costs) / count
        return {
            "success": True,
            "window_found": True,
            "price_unit": "ct/kWh",
            "window": {
                "start": start.isoformat(),
                "price_mean": price,
                "intervals": [
                    {"starts_at": quarter.isoformat(), "price": cost}
                    for quarter, cost in zip(quarters, costs, strict=True)
                ],
            },
            "price_comparison": {
                "start_now": {"price_mean": 24.25, "price_difference": 24.25 - price, "savings_percent": 41.2}
            },
        }

    hass.services.async_register(
        "tibber_prices", "find_cheapest_block", find_cheapest_block, supports_response=SupportsResponse.OPTIONAL
    )

    home.device_id = _device(hass, "home_connect", "Appliance")
    phone_id = _device(hass, "mobile_app", "Phone")
    home.messages = async_mock_service(hass, "notify", "mobile_app_phone")

    assert await async_setup_component(hass, "input_text", {"input_text": {"memory": {"max": memory_max}}})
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
                        # The night rules are off unless a test sets them.
                        "night_start": inputs.get("must_finish_by", "07:00:00"),
                        "finish_late": "no",
                        "latest_start": "0",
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


async def test_home_connect_alt_dishwasher_needs_no_duration_sensor(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Without a duration sensor the fallback applies, so the input is optional."""
    hass.states.async_set(CONNECTION, "on")
    hass.states.async_set(DOOR, "on")
    hass.states.async_set(REMOTE, "off")
    hass.states.async_set(OPERATION, f"{ALT}Ready")
    hass.states.async_set(PROGRAM, "Dishcare.Dishwasher.Program.Eco50")
    inputs = {key: value for key, value in ALT_INPUTS.items() if key != "runtime_sensor"}
    home = await _setup(hass, tmp_path, freezer, "home_connect_alt", inputs)

    await home.set(REMOTE, "on")

    assert home.searches[-1]["duration"] == "02:00:00"
    assert home.title == "🍽️ Dishwasher: Preview"


@pytest.mark.parametrize(
    ("min_savings", "expected"),
    [
        pytest.param(12, "starts right away", id="not-worth-waiting"),
        pytest.param(10, "starts about 02:30", id="enough"),
        pytest.param(0, "starts about 02:30", id="off"),
    ],
)
async def test_waiting_has_to_save_at_least_the_minimum(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, min_savings: int, expected: str
) -> None:
    """A cheaper window that saves too little is not waited for."""
    hass.states.async_set(CONNECTION, "on")
    hass.states.async_set(DOOR, "on")
    hass.states.async_set(REMOTE, "off")
    hass.states.async_set(OPERATION, f"{ALT}Ready")
    hass.states.async_set(RUNTIME, "2:25")
    hass.states.async_set(PROGRAM, "Dishcare.Dishwasher.Program.Eco50")
    home = await _setup(hass, tmp_path, freezer, "home_connect_alt", {**ALT_INPUTS, "min_savings": min_savings})

    await home.set(REMOTE, "on")

    assert expected in home.message
    assert ("would save only 10.0 ct/kWh" in home.message) == (min_savings == 12)


async def _night(hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, **inputs: object) -> Home:
    """Enable remote start at 22:00 with the night rules on, and return what was planned."""
    hass.states.async_set(CONNECTION, "on")
    hass.states.async_set(DOOR, "on")
    hass.states.async_set(REMOTE, "off")
    hass.states.async_set(OPERATION, f"{ALT}Ready")
    hass.states.async_set(RUNTIME, "2:25")
    hass.states.async_set(PROGRAM, "Dishcare.Dishwasher.Program.Eco50")
    defaults = {"night_start": "22:00:00", "finish_late": "auto", "latest_start": "auto"}
    return await _setup(hass, tmp_path, freezer, "home_connect_alt", {**ALT_INPUTS, **defaults, **inputs})


def _morning_rise(quarter: datetime) -> float:
    """Cheap until 05:00, a little more until 06:00, expensive after that."""
    local = dt_util.as_local(quarter)
    if 6 <= local.hour < 12:
        return 40.0
    return 16.0 if local.hour == 5 else 14.25


@pytest.mark.parametrize(
    ("inputs", "expected", "fresh"),
    [
        pytest.param({"appliance_type": "washing_machine"}, "starts about 03:30", True, id="washer"),
        pytest.param(
            {"appliance_type": "washing_machine", "must_finish_by": "09:00:00"},
            "starts about 03:30",
            True,
            id="late-riser",
        ),
        pytest.param(
            {"appliance_type": "washing_machine", "min_savings": 0}, "starts about 02:30", True, id="no-extra"
        ),
        pytest.param({"appliance_type": "dryer"}, "starts about 01:00", True, id="dryer-within-three-hours"),
        pytest.param({"appliance_type": "dishwasher"}, "starts about 23:00", False, id="dishwasher"),
    ],
)
async def test_laundry_ends_as_late_as_hardly_costs_more(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    inputs: dict[str, object],
    expected: str,
    fresh: bool,
) -> None:
    """The morning rise, not a fixed number of hours, decides how late a wash ends."""
    home = await _night(hass, tmp_path, freezer, **inputs)
    home.window_in = timedelta(hours=1)
    home.price_at = _morning_rise

    await home.set(REMOTE, "on")

    assert expected in home.message
    assert ("nothing sits finished" in home.message) == fresh


async def test_at_night_the_dishwasher_waits_however_little_it_saves(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Nobody is there to unload it, so starting right away gains nothing."""
    home = await _night(hass, tmp_path, freezer, min_savings=12)
    home.late_price = 14.25

    await home.set(REMOTE, "on")

    assert len(home.searches) == 1
    assert "starts about 02:30" in home.message


@pytest.mark.parametrize(("night_price", "start"), [(14.25, "04:30"), (30.0, "22:30")], ids=["as cheap", "dearer"])
async def test_a_program_moves_into_the_night_only_at_hardly_more(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, night_price: float, start: str
) -> None:
    """The night is compared with the cheapest window of all, not only with itself."""
    home = await _night(hass, tmp_path, freezer, appliance_type="washing_machine")
    home.window_in = timedelta(minutes=30)
    home.late_price = night_price

    await home.set(REMOTE, "on")

    assert f"starts about {start}" in home.message


def _stepped_night(quarter: datetime) -> float:
    """A little dearer step by step: 10 until midnight, then 11, 12 from 04:00 and 13 from 07:00."""
    hour = dt_util.as_local(quarter).hour
    if hour >= 22:
        return 10.0
    if hour < 4:
        return 11.0
    return 12.0 if hour < 7 else 13.0


async def test_the_latest_window_that_holds_against_the_cheapest_wins(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A later, dearer window in the night span does not hide an earlier one that is cheap enough."""
    home = await _night(
        hass,
        tmp_path,
        freezer,
        appliance_type="washing_machine",
        must_finish_by="12:00:00",
        min_savings=2,
    )
    home.window_in = timedelta(minutes=30)
    home.price_at = _stepped_night

    await home.set(REMOTE, "on")

    assert "starts about 05:30" in home.message


def _find_variable(node: object, name: str) -> str | None:
    """Return the template of a variable, wherever in the blueprint it is set."""
    if isinstance(node, dict):
        if name in node:
            return str(node[name])
        children = list(node.values())
    else:
        children = node if isinstance(node, list) else []
    return next((found for child in children if (found := _find_variable(child, name))), None)


@pytest.mark.parametrize("blueprint", FAMILY)
@pytest.mark.parametrize(
    ("deadline", "start"),
    [
        ("2027-03-28T07:00:00+02:00", "2027-03-27T22:00:00+01:00"),
        ("2026-10-25T07:00:00+01:00", "2026-10-24T22:00:00+02:00"),
    ],
    ids=["spring forward", "fall back"],
)
async def test_the_night_starts_on_the_clock_when_it_changes(
    hass: HomeAssistant, blueprint: str, deadline: str, start: str
) -> None:
    """Nine hours before 07:00 is not 22:00 on the night the clock changes."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    source = _find_variable(load_yaml_dict(str(BLUEPRINTS / f"appliance_{blueprint}.yaml"))["actions"], "night_ts")
    assert source

    rendered = Template(source, hass).async_render({"deadline": deadline, "night_start": "22:00:00"})

    assert rendered == datetime.fromisoformat(start).timestamp()


async def test_wet_laundry_does_not_wait_longer_than_three_hours(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The dryer only searches windows that start in time, and picks none after that."""
    home = await _night(hass, tmp_path, freezer, appliance_type="dryer")
    home.window_in = timedelta(hours=1)
    home.price_at = _morning_rise

    await home.set(REMOTE, "on")

    assert home.searches[0]["must_finish_by"].startswith("2026-12-15T03:30:00")
    assert home.searches[-1]["search_start"].startswith("2026-12-15T01:00:00")


async def test_washer_overnight_is_planned_with_the_dryer_after_getting_up(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """At 22:00 only the washing that ends near the morning leaves someone to move the laundry."""
    home = await _night(hass, tmp_path, freezer, appliance_type="washing_machine", followup_minutes=150)
    home.price_at = _morning_rise

    await home.set(REMOTE, "on")

    dryer = next(search for search in home.searches if search.get("search_start", "").startswith("2026-12-15T07"))
    # The dryer may start up to three hours after getting up.
    assert dryer["duration"] == "02:30:00"
    assert dryer["search_start"].startswith("2026-12-15T07:00:00")
    assert dryer["must_finish_by"].startswith("2026-12-15T12:30:00")
    # No time is left today to move the laundry over before the night.
    assert not any("power_profile" in search for search in home.searches)
    assert "starts about 03:30" in home.message
    assert "Drying afterwards is part of the plan." in home.message


async def test_the_cheaper_of_both_drying_plans_wins(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """With time left before the night, washing and drying today competes with the morning."""
    home = await _night(
        hass, tmp_path, freezer, appliance_type="washing_machine", followup_minutes=150, night_start="02:00:00"
    )
    home.window_in = timedelta(minutes=30)
    home.late_price = 16.0

    await home.set(REMOTE, "on")

    day = next(search for search in home.searches if "power_profile" in search)
    # 2:25 of washing is ten quarter hours, one to move over, ten of drying.
    assert day["power_profile"] == [100] * 10 + [1] + [200] * 10
    assert day["must_finish_by"].startswith("2026-12-15T04:45:00")
    assert home.searches[-1]["search_start"].startswith("2026-12-14T22:30:00")
    assert "Drying afterwards is part of the plan." in home.message


async def test_a_helper_replaces_the_start_of_the_night(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """With the night moved past the end of the program, little saving is not worth waiting for."""
    hass.states.async_set("input_datetime.night", "04:00:00")

    home = await _night(hass, tmp_path, freezer, min_savings=12, night_start_override="input_datetime.night")
    await home.set(REMOTE, "on")

    assert "starts about" not in home.message.split(".")[0]


async def test_a_dryer_ignores_drying_afterwards(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Only a washer has a dryer behind it."""
    home = await _night(hass, tmp_path, freezer, appliance_type="dryer", followup_minutes=150)

    await home.set(REMOTE, "on")

    assert not any("power_profile" in search for search in home.searches)


DRYING = "Drying afterwards is part of the plan."
WITHOUT = "This time without dryer"
WITH = "This time with dryer"
DRYER_HELPER = "input_boolean.dryer"


def _buttons(home: Home) -> list[str]:
    return [action["title"] for action in home.messages[-1].data["data"]["actions"]]


async def _dry_night(hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, **inputs: object) -> Home:
    """Return a washer in the evening whose laundry may go into the dryer."""
    home = await _night(
        hass, tmp_path, freezer, **{"appliance_type": "washing_machine", "memory_helper": MEMORY, **inputs}
    )
    home.price_at = _morning_rise
    return home


async def test_one_load_goes_without_the_dryer(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The button plans anew at once, can be taken back, and the next load dries again."""
    home = await _dry_night(hass, tmp_path, freezer, followup_minutes=150)
    await home.set(REMOTE, "on")
    assert DRYING in home.message
    assert _buttons(home)[3] == WITHOUT

    await home.press("NODRYER", home.device_id)
    assert DRYING not in home.message
    assert _buttons(home)[3] == WITH

    await home.press("DRYER", home.device_id)
    assert DRYING in home.message

    await home.press("NODRYER", home.device_id)
    await home.set(REMOTE, "off")
    await home.set(REMOTE, "on")
    assert DRYING in home.message


async def test_the_choice_about_the_dryer_outlives_another_button_and_the_start(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """It holds until the program is sent, and is forgotten with it."""
    home = await _dry_night(hass, tmp_path, freezer, followup_minutes=150)
    await home.set(REMOTE, "on")
    await home.press("NODRYER", home.device_id)
    await home.press("EARLIER", home.device_id)
    assert _buttons(home)[3] == WITH

    # Asks for the cheapest plan again, still for this load.
    await home.press("NODRYER", home.device_id)
    memory = hass.states.get(MEMORY).state.split(";")
    assert len(memory) == 14
    assert float(memory[0]) == 0
    assert int(memory[13]) == 4

    async def start_program(call: ServiceCall) -> None:
        hass.states.async_set(OPERATION, f"{ALT}DelayedStart")

    hass.services.async_register("home_connect_alt", "start_program", start_program)
    home.searches.clear()
    hass.states.async_set(DOOR, "off")
    await tick_through(hass, freezer, 40)

    assert home.searches
    assert not any(search.get("search_start", "").startswith("2026-12-15T07") for search in home.searches)
    assert int(hass.states.get(MEMORY).state.split(";")[13]) == 0


async def test_the_choice_about_the_dryer_survives_a_start_that_was_not_accepted(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The load is still the same one when the door is closed again."""
    home = await _dry_night(hass, tmp_path, freezer, followup_minutes=150)
    async_mock_service(hass, "home_connect_alt", "start_program")
    await home.set(REMOTE, "on")
    await home.press("NODRYER", home.device_id)
    hass.states.async_set(DOOR, "off")
    await tick_through(hass, freezer, 80)
    assert home.title.endswith("start not confirmed")

    async def start_program(call: ServiceCall) -> None:
        hass.states.async_set(OPERATION, f"{ALT}DelayedStart")

    hass.services.async_register("home_connect_alt", "start_program", start_program)
    await home.set(DOOR, "on")
    hass.states.async_set(DOOR, "off")
    await tick_through(hass, freezer, 40)

    assert home.title.endswith("start scheduled")
    assert DRYING not in home.message
    assert int(hass.states.get(MEMORY).state.split(";")[13]) == 0


@pytest.mark.parametrize("failed_start", [False, True])
async def test_an_old_choice_about_the_dryer_does_not_reach_a_later_load(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, failed_start: bool
) -> None:
    """After a lost connection Remote Start may be on without a new preview."""
    home = await _dry_night(hass, tmp_path, freezer, followup_minutes=150)
    async_mock_service(hass, "home_connect_alt", "start_program")
    await home.set(REMOTE, "on")
    await home.press("NODRYER", home.device_id)
    if failed_start:
        hass.states.async_set(DOOR, "off")
        await tick_through(hass, freezer, 80)
        assert home.title.endswith("start not confirmed")
        await home.set(DOOR, "on")

    async def start_program(call: ServiceCall) -> None:
        hass.states.async_set(OPERATION, f"{ALT}DelayedStart")

    hass.services.async_register("home_connect_alt", "start_program", start_program)
    freezer.tick(timedelta(days=2))
    hass.states.async_set(DOOR, "off")
    await tick_through(hass, freezer, 40)

    assert home.title.endswith("start scheduled")
    assert DRYING in home.message


@pytest.mark.parametrize(
    ("minutes", "helper", "dries", "dryer"),
    [
        (150, "on", True, "02:30:00"),
        (150, "off", False, "02:30:00"),
        # Only the helper is set: two hours are assumed.
        (0, "on", True, "02:00:00"),
        (0, "off", False, "02:00:00"),
    ],
)
async def test_a_helper_says_whether_laundry_usually_goes_into_the_dryer(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    minutes: int,
    helper: str,
    dries: bool,
    dryer: str,
) -> None:
    """The button always offers the opposite of what applies."""
    hass.states.async_set(DRYER_HELPER, helper)
    home = await _dry_night(hass, tmp_path, freezer, followup_minutes=minutes, followup_helper=DRYER_HELPER)

    await home.set(REMOTE, "on")
    assert (DRYING in home.message) is dries
    assert _buttons(home)[3] == (WITHOUT if dries else WITH)

    await home.press("NODRYER" if dries else "DRYER", home.device_id)
    assert (DRYING in home.message) is not dries
    assert dryer in [search["duration"] for search in home.searches]


@pytest.mark.parametrize(
    "inputs",
    [
        {},
        {"appliance_type": "dryer", "followup_minutes": 150},
        {"followup_minutes": 150, "latest_start": "3"},
        {"followup_minutes": 150, "preview_buttons": ["earlier", "later", "now", "send"]},
    ],
)
async def test_no_button_about_a_dryer_that_is_not_planned(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, inputs: dict[str, object]
) -> None:
    """Without a dryer behind the washer nothing changes."""
    home = await _dry_night(hass, tmp_path, freezer, **inputs)

    await home.set(REMOTE, "on")

    assert not {WITH, WITHOUT} & set(_buttons(home))


LOADS = "input_number.loads"


async def _series(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, loads: int, **inputs: object
) -> Home:
    """A washer at 22:00 with loads left to do before a night that starts at 04:00."""
    hass.states.async_set(LOADS, f"{loads}.0")
    home = await _night(
        hass,
        tmp_path,
        freezer,
        appliance_type="washing_machine",
        night_start="04:00:00",
        loads_helper=LOADS,
        **inputs,
    )
    home.window_in = timedelta(minutes=30)
    await home.set(REMOTE, "on")
    return home


async def test_a_series_without_room_to_wait_starts_as_soon_as_it_can(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Two more loads of 2:45 each leave this one only the next quarter hour."""
    home = await _series(hass, tmp_path, freezer, 3)

    assert home.searches[0]["must_finish_by"].startswith("2026-12-15T00:45:00")
    assert "Time until 04:00 is short for the loads after this one (2), so this one does not wait." in home.message


async def test_a_series_waits_within_the_room_it_has(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """One more load: this one has to end by 01:15."""
    home = await _series(hass, tmp_path, freezer, 2)

    assert home.searches[0]["must_finish_by"].startswith("2026-12-15T01:15:00")
    assert "Time is kept free until 04:00 for the loads after this one (1)." in home.message


async def test_the_last_load_is_planned_as_usual(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Nothing is kept free behind the last load."""
    home = await _series(hass, tmp_path, freezer, 1)

    assert home.searches[0]["must_finish_by"].startswith("2026-12-15T07:00:00")
    assert "loads after this one" not in home.message


async def test_a_finished_wash_counts_the_series_down(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The helper is set to what is left, and the notification asks for the next load."""
    values: list[dict[str, Any]] = []

    async def set_value(call: ServiceCall) -> None:
        values.append(dict(call.data))

    hass.services.async_register("input_number", "set_value", set_value)
    home = await _series(hass, tmp_path, freezer, 2)

    await home.set(OPERATION, f"{ALT}Run")
    await home.wait(45 * 60)
    await home.set(OPERATION, f"{ALT}Finished")

    assert values == [{"entity_id": [LOADS], "value": 1}]
    assert "Loads still to wash: 1. Put the next one in." in home.message


async def test_draining_or_spinning_does_not_count_as_a_load(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A program of a few minutes is reported, and the series stays as it is."""
    values = async_mock_service(hass, "input_number", "set_value")
    home = await _series(hass, tmp_path, freezer, 2)

    await home.set(OPERATION, f"{ALT}Run")
    await home.wait(2 * 60)
    await home.set(OPERATION, f"{ALT}Finished")

    assert not values
    assert "finished" in home.title
    assert "Loads still to wash" not in home.message


async def test_a_dropout_near_the_end_still_counts_the_load(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A lost connection resets when the state changed, not when the wash started."""
    values = async_mock_service(hass, "input_number", "set_value")
    home = await _series(hass, tmp_path, freezer, 2, memory_helper="input_text.memory")

    await home.set(OPERATION, f"{ALT}Ready")
    await home.set(OPERATION, f"{ALT}Run")
    await home.wait(45 * 60)
    await home.set(OPERATION, "unavailable")
    await home.set(OPERATION, f"{ALT}Run")
    await home.wait(2 * 60)
    await home.set(OPERATION, f"{ALT}Finished")

    assert [call.data["value"] for call in values] == [1]


@pytest.mark.parametrize("connected", ["on", "off"])
async def test_the_night_ends_a_series(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, connected: str
) -> None:
    """Loads nobody got to are forgotten, also while the washer is switched off."""
    values: list[dict[str, Any]] = []

    async def set_value(call: ServiceCall) -> None:
        values.append(dict(call.data))

    hass.services.async_register("input_number", "set_value", set_value)
    home = await _series(hass, tmp_path, freezer, 2)
    await home.set(CONNECTION, connected)

    await home.wait(6 * 3600 - 60)
    assert values == []
    await home.wait(60)

    assert values == [{"entity_id": [LOADS], "value": 0}]


@pytest.mark.parametrize(
    ("entity", "home_state", "away_state"),
    [("zone.home", "1", "0"), ("person.jo", "home", "Work"), ("binary_sensor.presence", "on", "off")],
)
async def test_a_series_ends_when_nobody_stays_home(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    entity: str,
    home_state: str,
    away_state: str,
) -> None:
    """A trip to the shop keeps the loads, two hours without anyone ends them."""
    values: list[dict[str, Any]] = []

    async def set_value(call: ServiceCall) -> None:
        values.append(dict(call.data))

    hass.services.async_register("input_number", "set_value", set_value)
    hass.states.async_set(entity, home_state)
    home = await _series(hass, tmp_path, freezer, 2, away_entity=entity)

    await home.set(entity, away_state)
    await home.wait(1800)
    await home.set(entity, home_state)
    await home.wait(7200)
    assert values == []

    await home.set(entity, away_state)
    await home.wait(7200)

    assert values == [{"entity_id": [LOADS], "value": 0}]


async def test_a_finished_program_is_reported_silently_when_conditions_say_no(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Asleep or away, the result still arrives, without a sound or buttons."""
    hass.states.async_set("input_boolean.awake", "off")
    home = await _night(
        hass,
        tmp_path,
        freezer,
        appliance_type="washing_machine",
        notify_conditions=[{"condition": "state", "entity_id": "input_boolean.awake", "state": "on"}],
    )
    await home.set(REMOTE, "on")

    await home.set(OPERATION, f"{ALT}Run")
    await home.set(OPERATION, f"{ALT}Finished")

    assert "finished" in home.messages[-1].data["title"]
    assert "Time to take out the laundry" in home.message
    assert home.messages[-1].data["data"]["push"]["interruption-level"] == "passive"
    assert home.messages[-1].data["data"]["channel"] == "Tibber Prices: quiet"
    assert home.messages[-1].data["data"]["importance"] == "low"
    assert not home.messages[-1].data["data"]["actions"]


async def test_no_reminder_while_the_door_stands_open(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A door that was opened unnoticed means the laundry is out."""
    home = await _night(hass, tmp_path, freezer, appliance_type="washing_machine", memory_helper=MEMORY)
    hass.states.async_set(DOOR, "off")
    await home.set(REMOTE, "on")
    await home.set(OPERATION, f"{ALT}Run")
    hass.states.async_set(DOOR, "on")
    await home.set(OPERATION, f"{ALT}Finished")

    await home.wait(1801)

    assert home.message == "clear_notification"


async def test_home_connect_alt_dishwasher_that_switches_itself_off_still_reminds(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Inactive with the door closed means the dishes are still inside."""
    home = await _night(hass, tmp_path, freezer, memory_helper=MEMORY)
    hass.states.async_set(DOOR, "off")
    await home.set(REMOTE, "on")
    await home.set(OPERATION, f"{ALT}Run")
    await home.set(OPERATION, f"{ALT}Finished")
    await home.set(OPERATION, f"{ALT}Inactive")

    await home.wait(3601)

    assert "in the dishwasher for 1 h" in home.message


async def test_home_connect_alt_reads_a_finish_time_as_the_duration(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The dishwasher reports when it would be done if started at the time of the report."""
    hass.states.async_set(CONNECTION, "on")
    hass.states.async_set(DOOR, "on")
    hass.states.async_set(REMOTE, "off")
    hass.states.async_set(OPERATION, f"{ALT}Ready")
    hass.states.async_set(PROGRAM, "Dishcare.Dishwasher.Program.Eco50")
    home = await _setup(hass, tmp_path, freezer, "home_connect_alt", ALT_INPUTS)
    hass.states.async_set(RUNTIME, (dt_util.utcnow() + timedelta(hours=3, minutes=35)).isoformat())
    await home.wait(1800)

    await home.set(REMOTE, "on")

    assert home.searches[-1]["duration"] == "03:45:00"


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


@pytest.mark.parametrize("signal", ["event", "phase"])
async def test_home_connect_alt_announces_a_dryer_once_when_anti_crease_starts(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, signal: str
) -> None:
    """The appliance's event or its process phase come an hour before "Finished"."""
    phase = "sensor.dryer_process_phase"
    phases = "LaundryCare.Common.EnumType.ProcessPhase."
    hass.states.async_set(CONNECTION, "on")
    hass.states.async_set(DOOR, "off")
    hass.states.async_set(REMOTE, "off")
    hass.states.async_set(OPERATION, f"{ALT}Run")
    hass.states.async_set(phase, f"{phases}Drying")
    home = await _setup(
        hass,
        tmp_path,
        freezer,
        "home_connect_alt",
        {**ALT_INPUTS, "appliance_type": "dryer", "memory_helper": "input_text.memory", "process_phase_sensor": phase},
    )

    async def send(state: str) -> None:
        if signal == "phase":
            await home.set(phase, f"{phases}{state}")
            return
        hass.bus.async_fire(
            "home_connect_alt_event",
            {
                "device_id": home.device_id,
                "key": "LaundryCare.Dryer.Event.DryingProcessFinished",
                "value": "BSH.Common.EnumType.EventPresentState."
                + ("Present" if state == "GuardingWrinkle" else "Off"),
            },
        )
        await hass.async_block_till_done()

    await send("Cooldown")
    assert not home.messages

    await send("GuardingWrinkle")
    assert home.title == "Dryer finished"
    count = len(home.messages)

    await send("GuardingWrinkle")
    await home.set(OPERATION, f"{ALT}Finished")

    assert len(home.messages) == count


async def test_home_connect_alt_dishwasher_learns_the_duration_after_the_start(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The message names the real end and the passed deadline; the next plan uses the duration."""
    finish = "sensor.dishwasher_remaining_time"
    hass.states.async_set(CONNECTION, "on")
    hass.states.async_set(DOOR, "on")
    hass.states.async_set(REMOTE, "off")
    hass.states.async_set(OPERATION, f"{ALT}Ready")
    hass.states.async_set(PROGRAM, "Dishcare.Dishwasher.Program.Eco50")
    inputs = {key: value for key, value in ALT_INPUTS.items() if key != "runtime_sensor"}
    home = await _setup(
        hass,
        tmp_path,
        freezer,
        "home_connect_alt",
        {**inputs, "finish_sensor": finish, "must_finish_by": "05:00:00", "memory_helper": "input_text.memory"},
    )

    async def start_program(call: ServiceCall) -> None:
        home.starts.append(dict(call.data))
        hass.states.async_set(finish, (dt_util.utcnow() + timedelta(hours=3, minutes=35)).isoformat())
        hass.states.async_set(OPERATION, f"{ALT}DelayedStart")

    hass.services.async_register("home_connect_alt", "start_program", start_program)

    await home.set(REMOTE, "on")
    await home.set(DOOR, "off")
    await home.wait(4)

    assert "takes 3:35 h." in home.message
    assert "Finished around 06:05, starts about 02:30." in home.message
    assert "after your deadline at 05:00" in home.message

    await home.set(REMOTE, "off")
    await home.set(DOOR, "on")
    await home.set(OPERATION, f"{ALT}Ready")
    await home.set(REMOTE, "on")

    assert home.searches[-1]["duration"] == "03:45:00"


@pytest.mark.parametrize(
    ("blueprint", "ready", "run"),
    [("home_connect_alt", f"{ALT}Ready", f"{ALT}Run"), ("home_connect", "ready", "run")],
)
async def test_the_duration_shown_as_a_program_starts_is_learned(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    blueprint: str,
    ready: str,
    run: str,
) -> None:
    """A program started at the appliance teaches its duration to the next plan."""
    finish = "sensor.dishwasher_remaining_time"
    door = DOOR if blueprint == "home_connect_alt" else CORE_DOOR
    hass.states.async_set(CONNECTION, "on")
    hass.states.async_set(door, "on" if door == DOOR else "open")
    hass.states.async_set(REMOTE, "off")
    hass.states.async_set(OPERATION, ready)
    hass.states.async_set(PROGRAM, "Dishcare.Dishwasher.Program.Eco50")
    inputs = {key: value for key, value in ALT_INPUTS.items() if key != "runtime_sensor"}
    if blueprint == "home_connect":
        del inputs["program_entity"]
    home = await _setup(
        hass,
        tmp_path,
        freezer,
        blueprint,
        {**inputs, "door_sensor": door, "finish_sensor": finish, "memory_helper": MEMORY},
    )

    hass.states.async_set(finish, (dt_util.utcnow() + timedelta(hours=3, minutes=35)).isoformat())
    await home.set(OPERATION, run)
    await home.wait(6)
    await home.set(OPERATION, ready)
    await home.set(REMOTE, "on")

    assert home.searches[-1]["duration"] == "03:45:00"


async def test_home_connect_alt_names_the_reported_duration_instead_of_the_assumed_one(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A delayed finish keeps its end, so the reported duration moves the start."""
    finish = "sensor.dishwasher_remaining_time"
    hass.states.async_set(CONNECTION, "on")
    hass.states.async_set(DOOR, "on")
    hass.states.async_set(REMOTE, "off")
    hass.states.async_set(OPERATION, f"{ALT}Ready")
    hass.states.async_set(PROGRAM, "Dishcare.Dishwasher.Program.Eco50")
    inputs = {key: value for key, value in ALT_INPUTS.items() if key != "runtime_sensor"}
    home = await _setup(
        hass,
        tmp_path,
        freezer,
        "home_connect_alt",
        {**inputs, "finish_sensor": finish, "delay_mode": "finish_in"},
    )

    async def start_program(call: ServiceCall) -> None:
        hass.states.async_set(finish, (dt_util.utcnow() + timedelta(hours=3, minutes=35)).isoformat())
        hass.states.async_set(OPERATION, f"{ALT}DelayedStart")

    hass.services.async_register("home_connect_alt", "start_program", start_program)

    await home.set(REMOTE, "on")
    assert "so 2:00 h is assumed." in home.message
    await home.set(DOOR, "off")
    await home.wait(4)

    assert "Finished around 04:30, starts about 00:55." in home.message
    assert "The appliance says the program takes 3:35 h." in home.message
    assert "assumed" not in home.message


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


@pytest.mark.parametrize(
    ("blueprint", "action", "ready", "run", "runtime", "finish"),
    [
        ("home_connect_alt", ("home_connect_alt", "start_program"), f"{ALT}Ready", f"{ALT}Run", "2:25", "00:25"),
        ("home_connect", ("home_connect", "start_selected_program"), "ready", "run", "8700", "00:25"),
    ],
)
async def test_an_appliance_that_drops_the_delay_is_reported(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    blueprint: str,
    action: tuple[str, str],
    ready: str,
    run: str,
    runtime: str,
    finish: str,
) -> None:
    """A program that runs although a delay was sent is not reported as scheduled."""
    door = DOOR if blueprint == "home_connect_alt" else CORE_DOOR
    hass.states.async_set(CONNECTION, "on")
    hass.states.async_set(door, "on" if door == DOOR else "open")
    hass.states.async_set(REMOTE, "off")
    hass.states.async_set(OPERATION, ready)
    hass.states.async_set(RUNTIME, runtime, {"unit_of_measurement": "s"} if runtime.isdigit() else {})
    hass.states.async_set(PROGRAM, "Dishcare.Dishwasher.Program.Eco50")
    inputs = {**ALT_INPUTS, "door_sensor": door}
    if blueprint == "home_connect":
        del inputs["program_entity"]
    home = await _setup(hass, tmp_path, freezer, blueprint, inputs)

    async def start(call: ServiceCall) -> None:
        hass.states.async_set(OPERATION, run)

    hass.services.async_register(*action, start)

    await home.set(REMOTE, "on")
    hass.states.async_set(door, "off" if door == DOOR else "closed")
    await tick_through(hass, freezer, 80)

    assert home.title == "⚠️ Dishwasher: started without delay"
    assert home.message.endswith(f"is already running. Finished around {finish}.")


@pytest.mark.parametrize(
    ("blueprint", "action", "ready", "waiting"),
    [
        ("home_connect_alt", ("home_connect_alt", "start_program"), f"{ALT}Ready", f"{ALT}DelayedStart"),
        ("home_connect", ("home_connect", "start_selected_program"), "ready", "delayedstart"),
    ],
)
async def test_a_cancelled_program_is_forgotten(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    blueprint: str,
    action: tuple[str, str],
    ready: str,
    waiting: str,
) -> None:
    """It never reports its end, so a later start by hand would stay unnoticed."""
    door = DOOR if blueprint == "home_connect_alt" else CORE_DOOR
    hass.states.async_set(CONNECTION, "on")
    hass.states.async_set(door, "on" if door == DOOR else "open")
    hass.states.async_set(REMOTE, "off")
    hass.states.async_set(OPERATION, ready)
    hass.states.async_set(PROGRAM, "Dishcare.Dishwasher.Program.Eco50")
    inputs = {**ALT_INPUTS, "door_sensor": door, "memory_helper": MEMORY}
    del inputs["runtime_sensor"]
    if blueprint == "home_connect":
        del inputs["program_entity"]
    home = await _setup(hass, tmp_path, freezer, blueprint, inputs)

    async def start(call: ServiceCall) -> None:
        hass.states.async_set(OPERATION, waiting)

    hass.services.async_register(*action, start)

    await home.set(REMOTE, "on")
    await home.set(door, "off" if door == DOOR else "closed")
    await home.wait(4)
    assert float(hass.states.get(MEMORY).state.split(";")[7]) == 1
    assert home.title.endswith("start scheduled")

    await home.set(OPERATION, ready)

    assert float(hass.states.get(MEMORY).state.split(";")[7]) == 0
    assert home.message == "clear_notification"

    # A fault instead of a start: the warning still holds once the fault is gone.
    waiting = ready.replace("Ready", "Error").replace("ready", "error")
    await home.set(door, "on" if door == DOOR else "open")
    hass.states.async_set(door, "off" if door == DOOR else "closed")
    await tick_through(hass, freezer, 80)
    assert home.title.endswith("start not confirmed")

    await home.set(OPERATION, ready)

    assert float(hass.states.get(MEMORY).state.split(";")[7]) == 0
    assert home.title.endswith("start not confirmed")


@pytest.mark.parametrize(("blueprint", "ready"), [("home_connect_alt", f"{ALT}Ready"), ("home_connect", "ready")])
async def test_only_finish_earlier_is_told_that_it_cannot(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, blueprint: str, ready: str
) -> None:
    """'No delay' starts right away because somebody asked for just that."""
    door = DOOR if blueprint == "home_connect_alt" else CORE_DOOR
    hass.states.async_set(CONNECTION, "on")
    hass.states.async_set(door, "on" if door == DOOR else "open")
    hass.states.async_set(REMOTE, "off")
    hass.states.async_set(OPERATION, ready)
    hass.states.async_set(PROGRAM, "Dishcare.Dishwasher.Program.Eco50")
    inputs = {**ALT_INPUTS, "door_sensor": door, "memory_helper": MEMORY}
    del inputs["runtime_sensor"]
    if blueprint == "home_connect":
        del inputs["program_entity"]
    home = await _setup(hass, tmp_path, freezer, blueprint, inputs)
    home.window_in = timedelta(minutes=30)

    await home.set(REMOTE, "on")
    await home.press("NOW", home.device_id)
    assert "starts right away." in home.message
    assert "It cannot finish earlier." not in home.message

    await home.press("EARLIER", home.device_id)
    assert "It cannot finish earlier." in home.message


async def test_smart_plug_plans_one_load_without_the_dryer(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The choice shares a field of the memory with the phone that made it."""
    home, switched = await _setup_plug(
        hass, tmp_path, freezer, followup_minutes=150, night_start="22:00:00", finish_late="auto"
    )
    home.price_at = _morning_rise
    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")
    assert DRYING in home.message
    assert _buttons(home)[3] == WITHOUT

    await home.press("NODRYER", f"{PLUG}:1")
    assert DRYING not in home.message
    assert _buttons(home)[3] == WITH
    memory = hass.states.get(MEMORY).state.split(";")
    assert len(memory) == 11
    assert int(memory[9]) == 11

    await home.set("input_button.plan", "2026-12-14T21:05:00+00:00")
    assert DRYING in home.message
    assert switched == []


async def test_smart_plug_leaves_time_to_take_the_choice_about_the_dryer_back(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Nobody who changes the drying asks for a start, so a plan for right now still waits a moment."""
    home, switched = await _setup_plug(hass, tmp_path, freezer, followup_minutes=150)
    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")
    home.window_in = timedelta()

    await home.press("NODRYER", PLUG)
    assert switched == []
    assert "Now is the cheapest window" in home.message
    assert _buttons(home)[3] == WITH

    await home.wait(181)
    assert len(switched) == 1


@pytest.mark.parametrize(("button", "told"), [("NOW", False), ("EARLIER", True)])
async def test_smart_plug_tells_only_finish_earlier_that_it_cannot(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, button: str, told: bool
) -> None:
    """Both switch the plug on right away, but only one asked for something impossible."""
    home, switched = await _setup_plug(hass, tmp_path, freezer)
    home.window_in = timedelta(minutes=30)
    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")

    await home.press(button, PLUG)

    assert len(switched) == 1
    assert "starts right away." in home.message
    assert ("It cannot finish earlier." in home.message) is told


async def test_smart_plug_takes_old_reminders_off_the_phones_that_get_no_plan(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A new plan ends the reminders, so none may stay on a phone that only gets the later messages."""
    other_id = _device(hass, "mobile_app", "Kid")
    other = async_mock_service(hass, "notify", "mobile_app_kid")
    home, _ = await _setup_plug(hass, tmp_path, freezer, notify_devices_finished=[other_id])
    home.window_in = None
    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")
    await home.wait(1)
    await home.wait(7200)
    assert other[-1].data["title"] == "Washing machine finished"

    home.window_in = timedelta(hours=4, minutes=30)
    await home.set(PLUG, "off")
    await home.set("input_button.plan", "2026-12-14T23:30:00+00:00")

    assert other[-1].data["message"] == "clear_notification"


async def _setup_plug(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, memory_max: int = 255, **inputs: object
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
        memory_max=memory_max,
    )
    return home, switched


async def test_smart_plug_does_nothing_with_a_small_memory_helper(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The planned start lives in the helper, so a rejected write would lose it."""
    home, switched = await _setup_plug(hass, tmp_path, freezer, memory_max=100)
    notifications = async_mock_service(hass, "persistent_notification", "create")

    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")

    assert "255" in notifications[0].data["message"]
    assert notifications[0].data["notification_id"] == f"tibber_prices_memory_{PLUG}"
    assert home.searches == []
    assert switched == []


@pytest.mark.parametrize(("fields", "starts"), [(2, False), (11, True), (14, False)])
async def test_smart_plug_reads_only_a_memory_of_its_own_length(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, fields: int, starts: bool
) -> None:
    """Any other text belongs to another blueprint and must not switch anything on."""
    home, switched = await _setup_plug(hass, tmp_path, freezer)
    due = int(dt_util.now().timestamp()) + 60
    memory = [due, due + 3600] + [0] * (fields - 2)

    await home.set(MEMORY, ";".join(str(value) for value in memory))
    await home.wait(301)

    assert bool(switched) is starts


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


async def test_smart_plug_switches_on_late_after_the_automation_was_off(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A planned start that fell due while nothing listened is caught up with."""
    home, switched = await _setup_plug(hass, tmp_path, freezer)

    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")
    await hass.services.async_call("automation", "turn_off", {"entity_id": "all"}, blocking=True)
    await home.wait(5 * 3600)
    await hass.services.async_call("automation", "turn_on", {"entity_id": "all"}, blocking=True)
    assert not switched

    for _ in range(6):
        await home.wait(60)

    assert len(switched) == 1


@pytest.mark.parametrize(
    ("earliest_start", "search_start", "switched_on"),
    [
        pytest.param("20:00:00", "2026-12-14T22:00", 1, id="earliest-start-passed"),
        pytest.param("23:00:00", "2026-12-14T23:00", 0, id="earliest-start-ahead"),
        pytest.param("01:00:00", "2026-12-15T01:00", 0, id="after-midnight"),
        pytest.param("00:00:00", "2026-12-14T22:00", 1, id="any-time"),
    ],
)
async def test_smart_plug_skips_the_wait_only_once_it_may_switch_on(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    earliest_start: str,
    search_start: str,
    switched_on: int,
) -> None:
    """Saving too little switches on right away, but never before the earliest start."""
    home, switched = await _setup_plug(hass, tmp_path, freezer, min_savings=12, earliest_start=earliest_start)

    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")
    await home.wait(1)

    assert home.searches[-1]["search_start"].startswith(search_start)
    assert len(switched) == switched_on


async def test_smart_plug_without_a_window_still_waits_for_the_earliest_start(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Missing prices do not switch on a plug that may not be switched on yet."""
    home, switched = await _setup_plug(hass, tmp_path, freezer, earliest_start="23:00:00")
    home.window_in = None

    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")
    await home.wait(1)

    assert not switched
    assert "starts about 23:00" in home.message


async def test_smart_plug_reads_a_power_sensor_in_kilowatts(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A running appliance drawing 2 kW is not idle."""
    hass.states.async_set(POWER, "0", {"unit_of_measurement": "kW"})
    home, _ = await _setup_plug(hass, tmp_path, freezer, power_sensor=POWER)
    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")
    await home.wait(16201)
    await home.wait(7200)

    await home.set(POWER, "2.1", {"unit_of_measurement": "kW"})
    await home.set(POWER, "2", {"unit_of_measurement": "kW"})
    await home.wait(1801)
    assert home.title == "🧺 Washing machine: started"

    await home.set(POWER, "0.002", {"unit_of_measurement": "kW"})
    await home.wait(1801)
    assert home.title != "🧺 Washing machine: started"


@pytest.mark.parametrize(("watts", "asked"), [("2", True), ("2000", False)], ids=["idle", "started by hand"])
async def test_smart_plug_asks_for_an_open_washer_door(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, watts: str, asked: bool
) -> None:
    """With a door and a power sensor the plug knows that nothing is washing."""
    hass.states.async_set(POWER, "0", {"unit_of_measurement": "W"})
    hass.states.async_set(DOOR, "off")
    home, _ = await _setup_plug(hass, tmp_path, freezer, power_sensor=POWER, door_sensor=DOOR)
    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")
    await home.wait(16201)
    await home.set(POWER, "2000", {"unit_of_measurement": "W"})
    await home.wait(3600)
    await home.set(POWER, "2", {"unit_of_measurement": "W"})
    await home.wait(1801)
    await home.wait(60)
    await home.set(DOOR, "on")
    await home.set(DOOR, "off")
    await home.set(POWER, watts, {"unit_of_measurement": "W"})

    await home.wait(11 * 60)

    titles = [call.data.get("title") for call in home.messages]
    assert ("Washing machine: leave the door open" in titles) is asked


async def _washing_on_the_plug(hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory) -> Home:
    """A washer on a plug that has washed for an hour and draws 2 W again."""
    hass.states.async_set(POWER, "0", {"unit_of_measurement": "W"})
    hass.states.async_set(DOOR, "off")
    home, _ = await _setup_plug(hass, tmp_path, freezer, power_sensor=POWER, door_sensor=DOOR)
    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")
    await home.wait(16201)
    await home.set(POWER, "2000", {"unit_of_measurement": "W"})
    await home.wait(3600)
    await home.set(POWER, "2", {"unit_of_measurement": "W"})
    return home


@pytest.mark.parametrize("closed_after", [60, 12 * 60], ids=["long before the end is seen", "just before"])
async def test_smart_plug_notices_a_drum_emptied_before_the_end_is_seen(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, closed_after: int
) -> None:
    """No reminders for an empty drum, and the door still has to stay open."""
    home = await _washing_on_the_plug(hass, tmp_path, freezer)
    await home.wait(closed_after)
    await home.set(DOOR, "on")
    await home.set(DOOR, "off")

    for _ in range(45):
        await home.wait(60)

    titles = [call.data.get("title") for call in home.messages]
    assert titles.count("Washing machine: leave the door open") == 1
    assert "Laundry is waiting" not in titles


async def test_smart_plug_keeps_reminding_after_a_dropout_of_the_door_contact(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A contact that comes back is not a door that was opened."""
    home = await _washing_on_the_plug(hass, tmp_path, freezer)
    await home.wait(60)
    await home.set(DOOR, "unavailable")
    await home.set(DOOR, "off")

    for _ in range(50):
        await home.wait(60)

    titles = [call.data.get("title") for call in home.messages]
    assert "Laundry is waiting" in titles
    assert "Washing machine: leave the door open" not in titles


async def test_smart_plug_forgets_the_wet_drum_once_it_washes_again(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A soak of a program started by hand draws as little as an idle washer."""
    home = await _washing_on_the_plug(hass, tmp_path, freezer)
    for _ in range(32):
        await home.wait(60)
    await home.set(DOOR, "on")
    await home.set(DOOR, "off")
    await home.set(POWER, "2000", {"unit_of_measurement": "W"})
    await home.wait(120)
    await home.set(POWER, "2", {"unit_of_measurement": "W"})

    await home.wait(11 * 60)

    assert "Washing machine: leave the door open" not in [call.data.get("title") for call in home.messages]


async def test_smart_plug_counts_the_latest_start_from_the_earliest_start(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A limit counted from now would end before the plug may be switched on."""
    home, _ = await _setup_plug(hass, tmp_path, freezer, earliest_start="23:00:00", latest_start="3")

    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")

    assert home.searches[-1]["search_start"].startswith("2026-12-14T23:00:00")
    assert home.searches[-1]["must_finish_by"].startswith("2026-12-15T04:00:00")


async def test_smart_plug_shows_only_the_selected_buttons(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The plan of the plug takes the same selection."""
    home, _ = await _setup_plug(hass, tmp_path, freezer, preview_buttons=["now"])

    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")

    assert [action["title"] for action in home.messages[-1].data["data"]["actions"]] == ["No delay"]


async def test_smart_plug_starting_with_everybody_away_is_still_reported(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The plan was made at home, the start falls when nobody is."""
    home, switched = await _setup_plug(hass, tmp_path, freezer)
    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")
    phone = next(
        device
        for entry in hass.config_entries.async_entries("mobile_app")
        for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    )
    tracker = er.async_get(hass).async_get_or_create("device_tracker", "mobile_app", "phone", device_id=phone.id)
    await home.set(tracker.entity_id, "not_home")

    await home.wait(16201)

    assert len(switched) == 1
    assert home.title == "🧺 Washing machine: started"


async def test_smart_plug_button_of_a_second_phone_does_not_name_another_plug(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Home Assistant numbers a second plug of the same name plug_2, so the phone number needs another separator."""
    home, switched = await _setup_plug(hass, tmp_path, freezer)
    await home.set("input_button.plan", "2026-12-14T21:00:00+00:00")

    actions = [button["action"] for button in home.messages[-1].data["data"]["actions"]]
    assert actions
    assert all(action.endswith(f"_{PLUG}:1") for action in actions)

    await home.press("NOW", f"{PLUG}_2")
    assert not switched

    await home.press("NOW", f"{PLUG}:1")
    assert len(switched) == 1


async def test_shared_texts_are_identical_in_every_appliance_blueprint() -> None:
    """One wording for all integrations; only the smart plug has two texts of its own."""
    texts = {name: load_yaml_dict(str(BLUEPRINTS / f"appliance_{name}.yaml"))["variables"]["texts"] for name in FAMILY}
    local = texts["home_connect_local"]

    for name, blueprint in texts.items():
        extra = {
            "smart_plug": {"plug_check", "emptied_button"},
            # These learn the duration after the start.
            "home_connect": {"actual"},
            "home_connect_alt": {"actual"},
        }.get(name, set())
        assert set(blueprint) == set(local), name
        # Only Home Connect has a preview to confirm, a start by hand to catch and a delayed program.
        missing = (
            {"confirm", "by_hand_title", "by_hand", "by_hand_cancelled", "by_hand_not_cancelled"}
            | {"not_delayed", "ran_at_once", "assumed"}
            if name == "smart_plug"
            else set()
        )
        for language, strings in blueprint.items():
            assert set(strings) == (set(local[language]) | extra) - missing, (name, language)
            shared = {key: value for key, value in local[language].items() if key not in missing}
            assert {key: strings[key] for key in shared} == shared, (name, language)


def _person_templates(blueprint: str) -> list[str]:
    """Return every template that depends on which person a phone belongs to, with one name for the appliance."""
    found: list[str] = []

    def collect(node: object, name: str = "") -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                collect(value, key)
        elif isinstance(node, list):
            for value in node:
                collect(value, name)
        elif name == "actions":
            take = re.findall(r"{% set reminded.*?if reminded .*?%}", str(node), re.DOTALL)
            found.extend(text.replace("appliance_switch", "appliance_device") for text in take)
        elif name in {"people", "home_phones", "home_plan", "home_later", "owner_name"} or "people" in str(node):
            found.append(f"{name}: {node}")

    config = load_yaml_dict(str(BLUEPRINTS / f"appliance_{blueprint}.yaml"))
    collect({"variables": config["variables"], "actions": config["actions"]})
    return sorted(set(found))


@pytest.mark.parametrize("blueprint", [name for name in FAMILY if name != "home_connect_local"])
async def test_every_appliance_blueprint_finds_the_people_at_home_the_same_way(blueprint: str) -> None:
    """The Home Connect Local tests cover this logic for all of them."""
    local = _person_templates("home_connect_local")

    # Five variables, two plan_phones, reminder_phones, owner_phones and the button to take over.
    assert len(local) == 10
    assert _person_templates(blueprint) == local
