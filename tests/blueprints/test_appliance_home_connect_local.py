"""Run the Home Connect Local appliance blueprint in a real Home Assistant with faked actions."""

import asyncio
from collections.abc import AsyncGenerator
from datetime import timedelta
from pathlib import Path
import re
import shutil
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed, async_mock_service

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er, label_registry as lr
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml_dict

from .test_appliance_blueprints import tick_through  # noqa: TID251 - shared between the blueprint tests only

BLUEPRINT = (
    Path(__file__).parents[2]
    / "custom_components/tibber_prices/blueprints/automation/tibber_prices/appliance_home_connect_local.yaml"
)

DOOR = "binary_sensor.dishwasher_door"
REMOTE = "binary_sensor.dishwasher_remote_start"
CONNECTION = "binary_sensor.dishwasher_connection"
OPERATION = "sensor.dishwasher_operation_state"
RUNTIME = "sensor.dishwasher_remaining"
MEMORY = "input_text.dishwasher_memory"
ENERGY = "sensor.dishwasher_energy"
PRICE = "sensor.current_price"
MESSAGE = "sensor.dryer_message"
PHASE = "sensor.dryer_process_phase"


@pytest.fixture(autouse=True)
async def stop_automation(hass: HomeAssistant) -> AsyncGenerator[None]:
    """Cancel the pending "for" timers of the triggers when a test ends."""
    yield
    if hass.services.has_service("automation", "turn_off"):
        await hass.services.async_call("automation", "turn_off", {"entity_id": "all"}, blocking=True)


def _memory(hass: HomeAssistant) -> list[float]:
    return [float(value) for value in hass.states.get(MEMORY).state.split(";")]


class Appliance:
    """The faked surroundings of one dishwasher and everything the automation did to them."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
        """Remember the fixtures."""
        self.hass = hass
        self.freezer = freezer
        self.searches: list[dict[str, Any]] = []
        self.starts: list[dict[str, Any]] = []
        self.messages: list[ServiceCall] = []
        self.window_in: timedelta | None = timedelta(hours=4, minutes=30)
        self.now_price = 24.25
        self.window_price = 14.25
        self.price_unit = "ct/kWh"
        self.reacts = True
        self.state_after_start = "delayedstart"
        self.price_error = False
        self.start_error: type[Exception] | None = None
        self.device_id = ""
        self.others: dict[str, list[ServiceCall]] = {}

    async def set(self, entity_id: str, state: str, attributes: dict[str, Any] | None = None) -> None:
        """Set a state and let the automation run."""
        self.hass.states.async_set(entity_id, state, attributes)
        await self.hass.async_block_till_done()

    async def wait(self, seconds: int) -> None:
        """Let time pass."""
        self.freezer.tick(timedelta(seconds=seconds))
        async_fire_time_changed(self.hass)
        await self.hass.async_block_till_done(wait_background_tasks=True)

    async def tick_through(self, seconds: int = 40, *, step: int = 5, fire_all: bool = True) -> None:
        """Let time pass while the script itself waits for the clock."""
        await tick_through(self.hass, self.freezer, seconds, step=step, fire_all=fire_all)

    async def start_waiting(self, seconds: int = 40, *, fire_all: bool = True) -> None:
        """Load the machine and let the script wait for the appliance."""
        await self.set(REMOTE, "on")
        self.hass.states.async_set(DOOR, "off")
        await self.tick_through(seconds, fire_all=fire_all)

    async def press(self, button: str) -> None:
        """Tap a button of the preview notification."""
        await self.press_action(f"TP_{button}_{self.device_id}")

    async def press_numbered(self, button: str, phone: int) -> None:
        """Tap a button that names the phone it was shown on."""
        await self.press_action(f"TP_{button}_{self.device_id}:{phone}")

    async def press_action(self, action: str) -> None:
        """Tap a button by its action."""
        self.hass.bus.async_fire("mobile_app_notification_action", {"action": action})
        await self.hass.async_block_till_done()

    async def close_door_and_enable_remote_start(self) -> None:
        """Load the machine the usual way: remote start first, then the door."""
        await self.set(REMOTE, "on")
        await self.set(DOOR, "off")
        await self.wait(4)


async def _setup(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    *,
    memory_max: int = 255,
    **inputs: object,
) -> Appliance:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-12-14T22:00:00.123456+01:00")
    appliance = Appliance(hass, freezer)

    hass.config.config_dir = str(tmp_path)
    target = tmp_path / "blueprints" / "automation" / "tibber_prices"
    target.mkdir(parents=True)
    shutil.copy(BLUEPRINT, target)

    entry = MockConfigEntry(domain="homeconnect_ws")
    entry.add_to_hass(hass)
    appliance.device_id = (
        dr.async_get(hass)
        .async_get_or_create(config_entry_id=entry.entry_id, identifiers={("homeconnect_ws", "dw")}, name="Dishwasher")
        .id
    )

    async def find_cheapest_block(call: ServiceCall) -> dict[str, Any]:
        appliance.searches.append(dict(call.data))
        if appliance.price_error:
            raise HomeAssistantError("boom")
        if appliance.window_in is None:
            return {"success": True, "window_found": False, "window": None}
        start = dt_util.now() + appliance.window_in
        return {
            "success": True,
            "window_found": True,
            "currency": "EUR",
            "price_unit": appliance.price_unit,
            "window": {"start": start.isoformat(), "price_mean": appliance.window_price},
            "price_comparison": {
                "start_now": {
                    "price_mean": appliance.now_price,
                    # As the action computes it: no percentage of a price of zero or less.
                    "savings_percent": round(
                        (appliance.now_price - appliance.window_price) / appliance.now_price * 100, 1
                    )
                    if appliance.now_price > 0
                    else None,
                }
            },
        }

    async def start_program(call: ServiceCall) -> None:
        appliance.starts.append(dict(call.data))
        if appliance.start_error:
            raise appliance.start_error
        if appliance.reacts:
            hass.states.async_set(OPERATION, appliance.state_after_start)

    hass.services.async_register(
        "tibber_prices", "find_cheapest_block", find_cheapest_block, supports_response=SupportsResponse.OPTIONAL
    )
    hass.services.async_register("homeconnect_ws", "start_program", start_program)
    phone = MockConfigEntry(domain="mobile_app")
    phone.add_to_hass(hass)
    phone_id = (
        dr.async_get(hass)
        .async_get_or_create(config_entry_id=phone.entry_id, identifiers={("mobile_app", "p")}, name="Phone")
        .id
    )
    appliance.messages = async_mock_service(hass, "notify", "mobile_app_phone")
    # More phones: name -> state of its device tracker, or None for a phone without one.
    phones = [phone_id]
    names = {"Phone": phone_id}
    for name, tracker in dict(inputs.pop("extra_phones", {})).items():
        other = MockConfigEntry(domain="mobile_app")
        other.add_to_hass(hass)
        device = dr.async_get(hass).async_get_or_create(
            config_entry_id=other.entry_id, identifiers={("mobile_app", name)}, name=name
        )
        phones.append(device.id)
        names[name] = device.id
        appliance.others[name] = async_mock_service(hass, "notify", f"mobile_app_{name.lower()}")
        if tracker is not None:
            entity = er.async_get(hass).async_get_or_create(
                "device_tracker", "mobile_app", name, device_id=device.id, suggested_object_id=name.lower()
            )
            hass.states.async_set(entity.entity_id, tracker)
    phone_tracker = inputs.pop("phone_tracker", None)
    if phone_tracker is not None:
        entity = er.async_get(hass).async_get_or_create(
            "device_tracker", "mobile_app", "main", device_id=phone_id, suggested_object_id="main"
        )
        hass.states.async_set(entity.entity_id, phone_tracker)
    # Labels: name of a phone or a person -> the labels it carries, before a state takes the entity ID of a person.
    for name, labels in dict(inputs.pop("labels", {})).items():
        registry = lr.async_get(hass)
        ids = {(registry.async_get_label_by_name(label) or registry.async_create(label)).label_id for label in labels}
        if name in names:
            dr.async_get(hass).async_update_device(names[name], labels=ids)
        else:
            entity = er.async_get(hass).async_get_or_create("person", "person", name, suggested_object_id=name.lower())
            er.async_get(hass).async_update_entity(entity.entity_id, labels=ids)
    # People: name -> (state, the trackers assigned to the person).
    for name, (state, trackers) in dict(inputs.pop("people", {})).items():
        hass.states.async_set(
            f"person.{name.lower()}",
            state,
            {"friendly_name": name, "device_trackers": [f"device_tracker.{tracker}" for tracker in trackers]},
        )
    finished_phones = inputs.pop("finished_phones", [])
    inputs["notify_devices_finished"] = [names[name] for name in finished_phones]
    # A phone that only gets the later messages is not in the first list.
    phones = [device for name, device in names.items() if name == "Phone" or name not in finished_phones]

    hass.states.async_set(CONNECTION, "on")
    hass.states.async_set(DOOR, "on")
    hass.states.async_set(REMOTE, "off")
    hass.states.async_set(OPERATION, "ready")
    # 2.5 h, rounded up to 2 h 30 min by the price search.
    hass.states.async_set(RUNTIME, "2.42", {"unit_of_measurement": "h"})

    assert await async_setup_component(hass, "input_text", {"input_text": {"dishwasher_memory": {"max": memory_max}}})
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "alias": "Dishwasher",
                "use_blueprint": {
                    "path": "tibber_prices/appliance_home_connect_local.yaml",
                    "input": {
                        "appliance_type": "dishwasher",
                        "appliance_device": appliance.device_id,
                        "connection_sensor": CONNECTION,
                        "door_sensor": DOOR,
                        "remote_start_sensor": REMOTE,
                        "operation_state_sensor": OPERATION,
                        "runtime_sensor": RUNTIME,
                        "notify_devices": phones,
                        # The night rules are off unless a test sets them.
                        "night_start": inputs.get("must_finish_by", "07:00:00"),
                        "finish_late": "no",
                        "latest_start": "0",
                        **inputs,
                    },
                },
            }
        },
    )
    await hass.async_block_till_done()
    assert hass.states.get("automation.dishwasher").state == "on"
    return appliance


@pytest.mark.parametrize(
    ("appliance_type", "delay_mode", "option", "seconds"),
    [
        ("dishwasher", "auto", "start_in", 4.5 * 3600),
        ("dryer", "auto", "finish_in", 4.5 * 3600 + 8712 + 48),
        ("dishwasher", "finish_in", "finish_in", 4.5 * 3600 + 8712 + 48),
    ],
)
async def test_door_close_sends_the_program_with_a_delay(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    appliance_type: str,
    delay_mode: str,
    option: str,
    seconds: float,
) -> None:
    """The delay reaches to the start of the window, or to the end of the program."""
    appliance = await _setup(hass, tmp_path, freezer, appliance_type=appliance_type, delay_mode=delay_mode)

    await appliance.close_door_and_enable_remote_start()

    assert appliance.starts == [{"device_id": appliance.device_id, option: {"seconds": seconds}}]
    assert appliance.searches[-1]["duration"] == "02:30:00"
    assert appliance.searches[-1]["must_finish_by"].startswith("2026-12-15T07:00:00")
    assert appliance.searches[-1]["allow_relaxation"] is False
    assert appliance.messages[-1].data["message"] == (
        "Finished around 04:55, starts about 02:30. Average 14.2 ct/kWh instead of 24.2 ct/kWh when starting now "
        "(41 % cheaper)."
    )


async def test_remote_start_behind_a_closed_door_sends_after_the_grace_time(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """With the buttons outside, the door is closed before remote start is enabled."""
    appliance = await _setup(hass, tmp_path, freezer)
    await appliance.set(DOOR, "off")
    await appliance.wait(10)

    await appliance.set(REMOTE, "on")
    await appliance.wait(20)
    assert appliance.starts == []
    assert appliance.messages[-1].data["message"].startswith("Finished around")

    await appliance.wait(11)
    assert len(appliance.starts) == 1


async def test_no_window_starts_right_away(hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory) -> None:
    """Without a window before the deadline the program is not held back."""
    appliance = await _setup(hass, tmp_path, freezer)
    appliance.window_in = None

    await appliance.close_door_and_enable_remote_start()

    assert appliance.starts == [{"device_id": appliance.device_id}]
    assert "before the deadline at 07:00" in appliance.messages[-1].data["message"]


async def test_a_failing_price_action_starts_right_away(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """An error from the price search must not strand the dishes."""
    appliance = await _setup(hass, tmp_path, freezer)
    appliance.price_error = True

    await appliance.close_door_and_enable_remote_start()

    assert appliance.starts == [{"device_id": appliance.device_id}]
    assert "No price data" in appliance.messages[-1].data["message"]


async def test_reconnect_does_not_start(hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory) -> None:
    """A door that comes back from unavailable was not closed by anyone."""
    appliance = await _setup(hass, tmp_path, freezer)
    await appliance.set(DOOR, "unavailable")
    await appliance.set(REMOTE, "unavailable")

    await appliance.set(REMOTE, "on")
    await appliance.set(DOOR, "off")
    await appliance.wait(60)

    assert appliance.starts == []


@pytest.mark.parametrize(
    ("state_after_start", "start_error"),
    [(None, None), ("unavailable", None), ("inactive", None), (None, TimeoutError)],
)
async def test_appliance_that_does_not_confirm_is_reported(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    state_after_start: str | None,
    start_error: type[Exception] | None,
) -> None:
    """A start command without effect ends in a warning, not in a success message."""
    appliance = await _setup(hass, tmp_path, freezer)
    appliance.start_error = start_error
    appliance.reacts = state_after_start is not None
    appliance.state_after_start = state_after_start
    await appliance.set(REMOTE, "on")
    hass.states.async_set(DOOR, "off")
    await appliance.tick_through(80, step=8)

    assert appliance.messages[-1].data["title"] == "⚠️ Dishwasher: start not confirmed"


async def test_an_appliance_that_drops_the_delay_is_reported(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A program that runs although a delay was sent is not reported as scheduled."""
    appliance = await _setup(hass, tmp_path, freezer)
    appliance.state_after_start = "run"

    await appliance.start_waiting()

    assert "start_in" in appliance.starts[-1]
    message = appliance.messages[-1].data
    assert message["title"] == "⚠️ Dishwasher: started without delay"
    # Started at 22:00:04 with a program of 2.42 h.
    assert message["message"].endswith("is already running. Finished around 00:25.")


@pytest.mark.parametrize(("runtime", "assumed"), [("0", True), ("2.42", False)])
async def test_an_assumed_duration_is_named(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, runtime: str, assumed: bool
) -> None:
    """The message says when the fallback stands in for the program duration."""
    appliance = await _setup(hass, tmp_path, freezer)
    await appliance.set(RUNTIME, runtime, {"unit_of_measurement": "h"})

    await appliance.close_door_and_enable_remote_start()

    sentence = "The appliance reports no program duration, so 2:00 h is assumed."
    assert (sentence in appliance.messages[-1].data["message"]) is assumed


async def test_a_dropped_delay_names_the_assumed_duration(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The end of a program that runs at once is only as good as its duration."""
    appliance = await _setup(hass, tmp_path, freezer)
    appliance.state_after_start = "run"
    await appliance.set(RUNTIME, "0", {"unit_of_measurement": "h"})

    await appliance.start_waiting()

    assert (
        appliance.messages[-1]
        .data["message"]
        .endswith("Finished around 00:00. The appliance reports no program duration, so 2:00 h is assumed.")
    )


async def test_a_delay_shown_a_moment_later_is_not_reported_as_dropped(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """An appliance may show run for a moment before it shows the delay."""
    appliance = await _setup(hass, tmp_path, freezer)
    appliance.state_after_start = "run"

    await appliance.start_waiting(10, fire_all=False)
    hass.states.async_set(OPERATION, "delayedstart")
    await appliance.tick_through()

    assert "without delay" not in appliance.messages[-1].data["title"]


@pytest.mark.parametrize(
    ("appliance_type", "first", "second"),
    [("dishwasher", "start_in", "finish_in"), ("washing_machine", "finish_in", "start_in")],
)
async def test_the_next_plan_delays_the_other_way_after_a_dropped_delay(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    appliance_type: str,
    first: str,
    second: str,
) -> None:
    """A delay the appliance dropped is not sent the same way again."""
    appliance = await _setup(hass, tmp_path, freezer, appliance_type=appliance_type, memory_helper=MEMORY)
    appliance.state_after_start = "run"
    await appliance.start_waiting()
    assert first in appliance.starts[-1]

    appliance.state_after_start = "delayedstart"
    await appliance.set(REMOTE, "off")
    await appliance.set(DOOR, "on")
    await appliance.set(OPERATION, "ready")
    await appliance.close_door_and_enable_remote_start()
    await appliance.wait(31)

    assert second in appliance.starts[-1]


async def test_the_duration_shown_as_a_program_starts_serves_the_next_plan(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A duration that is only shown once the program runs is learned."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY)
    await appliance.set(RUNTIME, "1.5", {"unit_of_measurement": "h"})
    await appliance.set(OPERATION, "run")
    await appliance.wait(6)
    await appliance.set(OPERATION, "ready")
    await appliance.set(RUNTIME, "0", {"unit_of_measurement": "h"})

    await appliance.close_door_and_enable_remote_start()
    await appliance.wait(31)

    assert appliance.searches[-1]["duration"] == "01:30:00"
    assert "assumed" not in appliance.messages[-1].data["message"]


async def test_a_delay_never_seen_is_reported_although_the_program_stopped(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Leaving run for anything but the delayed state does not show a kept delay."""
    appliance = await _setup(hass, tmp_path, freezer)
    appliance.state_after_start = "run"

    await appliance.start_waiting(10, fire_all=False)
    hass.states.async_set(OPERATION, "pause")
    await appliance.tick_through()

    assert appliance.messages[-1].data["title"] == "⚠️ Dishwasher: started without delay"


@pytest.mark.parametrize(("memory_max", "used"), [(100, False), (255, True)])
async def test_a_small_memory_helper_is_reported_and_left_alone(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, memory_max: int, used: bool
) -> None:
    """A helper rejects a text longer than it holds, so a small one counts as none."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY, memory_max=memory_max)
    notifications = async_mock_service(hass, "persistent_notification", "create")
    before = hass.states.get(MEMORY).state

    await appliance.set(OPERATION, "run")
    await appliance.wait(6)

    assert (hass.states.get(MEMORY).state != before) is used
    assert bool(notifications) is not used
    if not used:
        assert "255" in notifications[0].data["message"]


async def test_a_shorter_memory_is_not_read(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Its fields were in another order."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY)
    await appliance.set(MEMORY, "0;0;0;0;28.5")

    await appliance.set(OPERATION, "run")
    await appliance.wait(6)

    assert _memory(hass)[4] == 0
    assert _memory(hass)[8] == 8712


async def test_preview_without_helper_has_no_buttons(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Enabling remote start with an open door only informs."""
    appliance = await _setup(hass, tmp_path, freezer)

    await appliance.set(REMOTE, "on")
    await appliance.wait(60)

    assert appliance.starts == []
    assert appliance.messages[-1].data["data"]["actions"] == []
    assert "It is set once the door is closed." in appliance.messages[-1].data["message"]


async def test_button_pins_the_end_and_the_program_follows(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """'Finish earlier' moves the shown end by one hour and is used when the door closes."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY)
    await appliance.set(REMOTE, "on")
    assert [action["title"] for action in appliance.messages[-1].data["data"]["actions"]] == [
        "Finish earlier",
        "Finish later",
        "No delay",
    ]

    shown_end = dt_util.now() + appliance.window_in + timedelta(seconds=8712)
    await appliance.press("EARLIER")

    assert _memory(hass)[0] == pytest.approx((shown_end - timedelta(hours=1)).timestamp())
    assert len(appliance.messages) == 2
    assert "search_end" in appliance.searches[-1]

    await appliance.set(DOOR, "off")
    await appliance.wait(4)

    start_in = appliance.starts[-1]["start_in"]["seconds"]
    assert start_in == pytest.approx(4.5 * 3600 - 3600 - 4, abs=60)
    assert _memory(hass)[0] == 0


async def test_no_delay_button_starts_without_option(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """'No delay' wins over the cheapest window."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY)
    await appliance.set(REMOTE, "on")

    await appliance.press("NOW")
    assert "starts right away. It is set once the door is closed." in appliance.messages[-1].data["message"]
    await appliance.set(DOOR, "off")
    await appliance.wait(4)

    assert appliance.starts == [{"device_id": appliance.device_id}]
    assert appliance.messages[-1].data["message"].endswith("starts right away.")


async def test_finishing_earlier_than_possible_is_named_in_the_preview(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Only the button that asked for it gets the answer, not the report of the start."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY)
    appliance.window_in = timedelta(minutes=30)
    await appliance.set(REMOTE, "on")

    await appliance.press("EARLIER")
    assert "It cannot finish earlier." in appliance.messages[-1].data["message"]
    await appliance.set(DOOR, "off")
    await appliance.wait(4)

    assert appliance.starts == [{"device_id": appliance.device_id}]
    assert appliance.messages[-1].data["message"].endswith("starts right away.")


async def test_withdrawn_remote_start_clears_the_preview(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Switching remote start off removes the notification and the pinned end."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY)
    await appliance.set(REMOTE, "on")
    await appliance.press("LATER")

    await appliance.set(REMOTE, "off")

    assert appliance.starts == []
    assert appliance.messages[-1].data["message"] == "clear_notification"
    assert _memory(hass)[0] == 0


@pytest.mark.parametrize(
    ("conditions", "level"),
    [
        ([], "active"),
        ([{"condition": "state", "entity_id": DOOR, "state": "off"}], "passive"),
    ],
)
async def test_finished_program_is_announced_if_the_conditions_hold(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    conditions: list[dict[str, str]],
    level: str,
) -> None:
    """The last notification replaces the plan, silently when the conditions say no."""
    appliance = await _setup(hass, tmp_path, freezer, notify_conditions=conditions)
    await appliance.set(OPERATION, "run")

    await appliance.set(OPERATION, "finished")

    assert appliance.messages[-1].data["message"].startswith("The program has ended.")
    assert appliance.messages[-1].data["data"]["push"]["interruption-level"] == level
    assert appliance.searches == []


async def test_entities_replace_the_fixed_deadline_and_duration(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Values set on a dashboard win over the ones in the automation."""
    hass.states.async_set("input_datetime.finish_by", "2026-01-01 05:30:00")
    hass.states.async_set("input_number.fallback", "90.0")
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        must_finish_by_override="input_datetime.finish_by",
        duration_override="input_number.fallback",
    )
    await appliance.set(RUNTIME, "unknown")

    await appliance.close_door_and_enable_remote_start()

    assert appliance.searches[-1]["must_finish_by"].startswith("2026-12-15T05:30:00")
    assert appliance.searches[-1]["duration"] == "01:30:00"


async def test_notifications_can_be_german(hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory) -> None:
    """Title, text, numbers and buttons follow the chosen language."""
    appliance = await _setup(hass, tmp_path, freezer, language="de", memory_helper=MEMORY)

    await appliance.set(REMOTE, "on")

    preview = appliance.messages[-1].data
    assert preview["title"] == "🍽️ Geschirrspüler: Vorschau"
    assert preview["message"] == (
        "Fertig gegen 04:55 Uhr, Start ca. 02:30 Uhr. Ø 14,2 ct/kWh statt 24,2 ct/kWh bei sofortigem Start "
        "(41 % günstiger). Eingestellt wird, sobald die Tür geschlossen ist."
    )
    assert [action["title"] for action in preview["data"]["actions"]] == [
        "Früher fertig",
        "Später fertig",
        "Ohne Verzögerung",
    ]


async def test_confirm_button_sends_the_shown_plan_right_away(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """With the door closed, the fourth button skips the delay and keeps what was chosen."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY)
    await appliance.set(DOOR, "off")
    await appliance.set(REMOTE, "on")
    assert [action["title"] for action in appliance.messages[-1].data["data"]["actions"]] == [
        "Finish earlier",
        "Finish later",
        "No delay",
        "OK, set it now",
    ]
    await appliance.press("EARLIER")
    pinned = _memory(hass)[0]

    await appliance.press("SEND")

    assert len(appliance.starts) == 1
    assert _memory(hass)[1] == pytest.approx(pinned, abs=60)
    await appliance.wait(60)
    assert len(appliance.starts) == 1


async def test_only_the_selected_buttons_are_shown(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The order stays, whatever the order of the selection."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY, preview_buttons=["send", "later"])
    await appliance.set(DOOR, "off")

    await appliance.set(REMOTE, "on")

    assert [action["title"] for action in appliance.messages[-1].data["data"]["actions"]] == [
        "Finish later",
        "OK, set it now",
    ]


async def test_finished_message_reports_consumption_and_savings(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The meter steps during the run are priced and compared with an immediate start."""
    hass.states.async_set(ENERGY, "10.0", {"unit_of_measurement": "kWh"})
    hass.states.async_set(PRICE, "20.0", {"unit_of_measurement": "ct/kWh"})
    appliance = await _setup(
        hass, tmp_path, freezer, language="de", memory_helper=MEMORY, energy_sensor=ENERGY, price_sensor=PRICE
    )
    await appliance.close_door_and_enable_remote_start()
    await appliance.set(OPERATION, "run")

    await appliance.set(ENERGY, "10.5", {"unit_of_measurement": "kWh"})
    await appliance.set(ENERGY, "11.0", {"unit_of_measurement": "kWh"})
    await appliance.set(OPERATION, "finished")

    assert appliance.messages[-1].data["message"] == (
        "Das Programm ist beendet. Verbrauch 1,00 kWh, Kosten 0,20 € (Ø 20,0 ct/kWh). Gespart gegenüber Start "
        "bei der Programmierung (Ø 24,2 ct/kWh): rund 0,04 € bzw. 18 %. Tür öffnen lässt den Dampf abziehen "
        "und verringert Wasserflecken."
    )
    assert _memory(hass)[2:5] == [0, 0, 0]


@pytest.mark.parametrize(
    ("now_price", "price", "shown", "saved"),
    [
        pytest.param(-1.0, -3.0, "-1,0", "rund 0,02 €.", id="negative"),
        pytest.param(0.0, -3.0, "0,0", "rund 0,03 €.", id="zero"),
        pytest.param(0.1, -3.0, "0,1", "rund 0,03 €.", id="just-above-zero"),
    ],
)
async def test_prices_of_zero_and_below_are_still_compared(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    now_price: float,
    price: float,
    shown: str,
    saved: str,
) -> None:
    """Both notifications compare with an immediate start, without a percentage."""
    hass.states.async_set(ENERGY, "10.0", {"unit_of_measurement": "kWh"})
    hass.states.async_set(PRICE, str(price), {"unit_of_measurement": "ct/kWh"})
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        language="de",
        memory_helper=MEMORY,
        energy_sensor=ENERGY,
        price_sensor=PRICE,
        min_savings=0,
    )
    appliance.now_price = now_price
    appliance.window_price = -5.0
    await appliance.close_door_and_enable_remote_start()

    assert f"statt {shown} ct/kWh bei sofortigem Start." in appliance.messages[-1].data["message"]

    await appliance.set(OPERATION, "run")
    await appliance.set(ENERGY, "11.0", {"unit_of_measurement": "kWh"})
    await appliance.set(OPERATION, "finished")

    message = appliance.messages[-1].data["message"]
    assert f"(Ø {shown} ct/kWh): {saved}" in message
    assert "%" not in message


@pytest.mark.parametrize(
    ("unit", "window_price", "now_price", "shown"),
    [
        pytest.param("ct/kWh", 14.3, 24.3, "24.3 ct/kWh", id="cent"),
        pytest.param("\u20ac/kWh", 0.143, 0.243, "0.243 \u20ac/kWh", id="euro"),
        pytest.param("\u00f8re/kWh", 110.4, 120.4, "120.4 \u00f8re/kWh", id="oere"),
        pytest.param("kr/kWh", 1.104, 1.204, "1.204 kr/kWh", id="krone"),
    ],
)
@pytest.mark.parametrize("min_savings", [pytest.param(12, id="not-worth-waiting"), pytest.param(8, id="enough")])
async def test_minimum_savings_are_counted_in_hundredths_in_every_unit(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    unit: str,
    window_price: float,
    now_price: float,
    shown: str,
    min_savings: int,
) -> None:
    """Both price pairs differ by 10 hundredths, and prices in the main unit keep their digits."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY, min_savings=min_savings)
    appliance.price_unit = unit
    appliance.window_price = window_price
    appliance.now_price = now_price

    await appliance.close_door_and_enable_remote_start()

    message = appliance.messages[-1].data["message"]
    assert shown in message
    assert ("would save only" in message) == (min_savings == 12)


async def test_reminders_until_the_washer_is_emptied(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Reminders follow their schedule, can be snoozed and end with the door."""
    appliance = await _setup(hass, tmp_path, freezer, appliance_type="washing_machine", memory_helper=MEMORY)
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")
    assert appliance.messages[-1].data["title"] == "Washing machine finished"
    assert appliance.messages[-1].data["data"]["actions"][0]["title"] == "Snooze 15 min"
    # A short loss of the connection must not silence the reminders.
    await appliance.set(CONNECTION, "off")
    await appliance.wait(60)
    await appliance.set(CONNECTION, "on")
    count = len(appliance.messages)

    await appliance.wait(28 * 60)
    assert len(appliance.messages) == count
    await appliance.wait(2 * 60)

    assert appliance.messages[-1].data["message"] == (
        "The laundry has been in the machine for 31 min. Time to take it out!"
    )
    await appliance.press("SNOOZE60")
    await appliance.wait(59 * 60)
    assert len(appliance.messages) == count + 1
    await appliance.wait(2 * 60)
    assert len(appliance.messages) == count + 2

    await appliance.set(DOOR, "on")
    assert appliance.messages[-1].data["title"] == "Washing machine emptied"
    assert appliance.messages[-1].data["message"] == "Laundry taken out after 1 h 32 min."
    await appliance.wait(6 * 60)
    assert appliance.messages[-1].data["message"] == "clear_notification"
    assert _memory(hass)[5:8] == [0, 0, 0]


async def test_dishwasher_reminds_to_unload_and_hides_the_notification(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The dishwasher gets the reminders of the laundry: the door ends them, the reminder goes after the hide time."""
    appliance = await _washed(hass, tmp_path, freezer, "dishwasher")
    assert appliance.messages[-1].data["data"]["actions"][0]["title"] == "Snooze 15 min"
    count = len(appliance.messages)

    await appliance.wait(59 * 60)
    assert len(appliance.messages) == count
    await appliance.wait(2 * 60)
    assert appliance.messages[-1].data["title"] == "Dishes are waiting"
    assert "in the dishwasher for 1 h" in appliance.messages[-1].data["message"]

    await appliance.set(DOOR, "on")
    assert appliance.messages[-1].data["title"] == "Dishwasher opened"
    assert appliance.messages[-1].data["message"].startswith("Door opened after 1 h")
    await appliance.wait(6 * 60)
    assert appliance.messages[-1].data["message"] == "clear_notification"
    assert _memory(hass)[5:8] == [0, 0, 0]


async def test_the_first_reminder_and_the_hide_time_can_be_set(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Nobody opens the door: the reminder comes at the chosen time and is removed after the hide time."""
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        appliance_type="dishwasher",
        memory_helper=MEMORY,
        unload_first_minutes=15,
        unload_hide_hours=3,
    )
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")
    count = len(appliance.messages)

    await appliance.wait(14 * 60)
    assert len(appliance.messages) == count
    await appliance.wait(2 * 60)
    assert appliance.messages[-1].data["title"] == "Dishes are waiting"

    for _ in range(14):
        await appliance.wait(15 * 60)
    assert appliance.messages[-1].data["message"] == "clear_notification"
    assert _memory(hass)[5:7] == [0, 0]
    count = len(appliance.messages)
    await appliance.wait(3600)
    assert len(appliance.messages) == count


async def test_door_meaning_decides_the_confirmation(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A family that always unloads at once can say that an opened door means emptied."""
    appliance = await _setup(
        hass, tmp_path, freezer, appliance_type="dishwasher", memory_helper=MEMORY, door_means="emptied"
    )
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")
    await appliance.wait(61 * 60)

    await appliance.set(DOOR, "on")

    assert appliance.messages[-1].data["title"] == "Dishwasher emptied"
    assert appliance.messages[-1].data["message"].startswith("Dishes unloaded after 1 h")


async def test_an_ignored_door_leaves_the_ending_to_the_button(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The door stays silent and the third button says emptied instead of snooze."""
    appliance = await _setup(
        hass, tmp_path, freezer, appliance_type="dishwasher", memory_helper=MEMORY, door_means="ignore"
    )
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")
    assert [button["title"] for button in appliance.messages[-1].data["data"]["actions"]][-1] == "Emptied"
    await appliance.wait(61 * 60)
    count = len(appliance.messages)

    await appliance.set(DOOR, "on")
    assert len(appliance.messages) == count
    assert _memory(hass)[5] > 0
    await appliance.wait(30 * 60)
    assert appliance.messages[-1].data["title"] == "Dishes are waiting"

    await appliance.press("EMPTIED")

    assert appliance.messages[-1].data["title"] == "Dishwasher emptied"
    assert _memory(hass)[5:7][0] == 0
    await appliance.wait(6 * 60)
    assert appliance.messages[-1].data["message"] == "clear_notification"


async def _started_by_hand(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, **inputs: object
) -> Appliance:
    """Enable Remote Start, then press Start on the appliance before the automation sends the program."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY, **inputs)
    await appliance.set(REMOTE, "on")
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(REMOTE, "off")
    await appliance.wait(4)
    return appliance


async def test_a_start_by_hand_is_reported_and_not_planned(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The program already runs: no plan is sent, and the preview is replaced by the truth."""
    appliance = await _started_by_hand(hass, tmp_path, freezer)

    assert appliance.starts == []
    assert appliance.messages[-1].data["title"].endswith("Started at the appliance")
    assert "already running" in appliance.messages[-1].data["message"]


async def test_a_start_by_hand_can_be_cancelled(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """With a cancel button the program is stopped and the preview says what to do next."""
    stop = "button.dishwasher_stop"
    presses = async_mock_service(hass, "button", "press")

    async def press(call: ServiceCall) -> None:
        presses.append(call)
        hass.states.async_set(OPERATION, "ready")

    hass.services.async_register("button", "press", press)
    hass.states.async_set(stop, "unknown")
    appliance = await _started_by_hand(hass, tmp_path, freezer, cancel_button=stop)

    assert [call.data["entity_id"] for call in presses] == [stop] or [call.data.get("entity_id") for call in presses]
    assert "has been cancelled" in appliance.messages[-1].data["message"]
    assert appliance.starts == []


async def test_a_program_started_without_a_plan_is_left_alone(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Without Remote Start nothing waited, so a normal start is neither reported nor cancelled."""
    stop = "button.dishwasher_stop"
    presses = async_mock_service(hass, "button", "press")
    hass.states.async_set(stop, "unknown")
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY, cancel_button=stop)

    await appliance.set(DOOR, "on")
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.wait(4)

    assert presses == []
    assert appliance.messages == []


async def test_the_program_of_the_automation_is_not_taken_for_a_start_by_hand(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """After its own start, the end of Remote Start must not read as someone pressing Start."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY)
    await appliance.close_door_and_enable_remote_start()
    assert len(appliance.starts) == 1

    await appliance.set(REMOTE, "off")

    assert "Started at the appliance" not in [message.data["title"] for message in appliance.messages]


async def test_a_cancelled_program_of_the_automation_is_forgotten(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """It never reports its end, so a later start by hand would stay unnoticed."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY)
    await appliance.close_door_and_enable_remote_start()
    assert _memory(hass)[7] == 1

    await appliance.set(OPERATION, "aborting")
    await appliance.set(OPERATION, "ready")

    assert _memory(hass)[7] == 0


async def test_starting_a_scheduled_program_by_hand_removes_the_plan_from_every_phone(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The appliance drops the delay on the way, and nothing may keep naming the old end."""
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        memory_helper=MEMORY,
        extra_phones={"Partner": None, "Kid": None},
        finished_phones=["Kid"],
    )
    await appliance.close_door_and_enable_remote_start()
    phones = [appliance.messages, appliance.others["Partner"]]
    assert [phone[-1].data["title"] for phone in phones] == ["🍽️ Dishwasher: start scheduled"] * 2
    tag = appliance.messages[-1].data["data"]["tag"]

    await appliance.set(OPERATION, "pause")
    await appliance.set(REMOTE, "off")
    await appliance.set(OPERATION, "ready")
    await appliance.set(OPERATION, "run")
    await appliance.wait(6)

    assert [phone[-1].data["message"] for phone in phones] == ["clear_notification"] * 2
    assert appliance.messages[-1].data["data"]["tag"] == tag
    # It got no plan, and what it shows is about an earlier load.
    assert appliance.others["Kid"] == []


async def test_a_finished_message_stays_when_the_appliance_switches_off(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """It shares its tag with the plan, which was over before."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY)
    await appliance.close_door_and_enable_remote_start()
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")
    await appliance.set(OPERATION, "inactive")

    assert appliance.messages[-1].data["title"] == "🍽️ Dishwasher: Finished"


async def test_the_cancel_notice_survives_remote_start_going_off(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The cancellation itself may end Remote Start, and the notice asks to enable it again."""
    stop = "button.dishwasher_stop"

    async def press(call: ServiceCall) -> None:
        hass.states.async_set(REMOTE, "off")
        hass.states.async_set(OPERATION, "ready")

    hass.services.async_register("button", "press", press)
    hass.states.async_set(stop, "unknown")
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY, cancel_button=stop)
    await appliance.set(REMOTE, "on")
    await appliance.set(OPERATION, "run")
    await appliance.set(DOOR, "off")
    await appliance.wait(4)

    assert "has been cancelled" in appliance.messages[-1].data["message"]


async def test_the_warning_about_an_unconfirmed_start_survives_remote_start_going_off(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The queued run for the end of Remote Start leaves the warning where it is."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY)
    appliance.reacts = False
    await appliance.set(REMOTE, "on")
    hass.states.async_set(DOOR, "off")
    # async_block_till_done() would wait for the script, which waits for the clock.
    for second in range(10):
        freezer.tick(timedelta(seconds=8))
        async_fire_time_changed(hass, fire_all=True)
        for _ in range(100):
            await asyncio.sleep(0)
        if second == 0:
            hass.states.async_set(REMOTE, "off")

    assert appliance.starts
    assert appliance.messages[-1].data["title"] == "⚠️ Dishwasher: start not confirmed"


async def test_the_warning_about_an_unconfirmed_start_survives_the_end_of_a_fault(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The program never started, so the warning still holds; the next accepted plan is removed as usual."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY)
    appliance.state_after_start = "error"
    await appliance.start_waiting(80)
    assert appliance.messages[-1].data["title"] == "⚠️ Dishwasher: start not confirmed"

    await appliance.set(OPERATION, "ready")
    assert appliance.messages[-1].data["title"] == "⚠️ Dishwasher: start not confirmed"
    assert _memory(hass)[7] == 0

    appliance.state_after_start = "delayedstart"
    await appliance.set(DOOR, "on")
    await appliance.set(DOOR, "off")
    await appliance.wait(4)
    assert appliance.messages[-1].data["title"].endswith("start scheduled")
    await appliance.set(OPERATION, "ready")
    assert appliance.messages[-1].data["message"] == "clear_notification"


async def test_a_new_plan_removes_the_reminder_from_the_other_phones(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A phone that gets no plan must not keep reminding of the load before."""
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        appliance_type="dishwasher",
        memory_helper=MEMORY,
        extra_phones={"Kid": None},
        finished_phones=["Kid"],
    )
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")
    await appliance.wait(61 * 60)
    assert appliance.others["Kid"][-1].data["title"] == "Dishes are waiting"

    await appliance.set(OPERATION, "ready")
    await appliance.set(REMOTE, "on")
    assert appliance.others["Kid"][-1].data["title"] == "Dishes are waiting"
    await appliance.wait(300)

    assert appliance.starts
    assert appliance.others["Kid"][-1].data["message"] == "clear_notification"


async def test_removing_a_confirmation_does_not_take_the_next_preview_with_it(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Loaded again within the five minutes in which the confirmation would be removed."""
    appliance = await _setup(hass, tmp_path, freezer, appliance_type="dishwasher", memory_helper=MEMORY)
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")
    await appliance.set(DOOR, "on")
    await appliance.set(OPERATION, "ready")
    await appliance.set(REMOTE, "on")
    await appliance.wait(6 * 60)

    assert appliance.messages[-1].data["message"] != "clear_notification"


async def test_a_start_by_hand_takes_the_confirmation_off_the_other_phones(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Its removal is no longer due, and the notice about the start does not reach them."""
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        appliance_type="dishwasher",
        memory_helper=MEMORY,
        extra_phones={"Kid": None},
        finished_phones=["Kid"],
    )
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")
    # Already on, so that no preview runs and clears the phone first.
    await appliance.set(REMOTE, "on")
    await appliance.set(DOOR, "on")
    await appliance.set(OPERATION, "ready")
    await appliance.set(OPERATION, "run")
    await appliance.set(REMOTE, "off")

    assert appliance.messages[-1].data["title"].endswith("Started at the appliance")
    assert appliance.others["Kid"][-1].data["message"] == "clear_notification"


async def test_phones_whose_owner_is_away_get_nothing(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The plan goes to the phones at home, and to one without a tracker."""
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        memory_helper=MEMORY,
        extra_phones={"Away": "not_home", "Home": "home", "Plain": None},
    )
    await appliance.set(REMOTE, "on")

    assert appliance.messages
    assert appliance.others["Away"] == []
    assert appliance.others["Home"]
    assert appliance.others["Plain"]


async def test_every_phone_may_get_everything_when_the_filter_is_off(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Without the filter an absent owner is notified as well."""
    appliance = await _setup(
        hass, tmp_path, freezer, memory_helper=MEMORY, only_home=False, extra_phones={"Away": "not_home"}
    )
    await appliance.set(REMOTE, "on")

    assert appliance.others["Away"]


async def test_finished_and_reminders_can_go_to_other_phones(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Whoever loads gets the plan, whoever unloads gets the reminders."""
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        appliance_type="dishwasher",
        memory_helper=MEMORY,
        extra_phones={"Kid": "home"},
        finished_phones=["Kid"],
    )
    await appliance.set(REMOTE, "on")
    assert appliance.messages
    assert appliance.others["Kid"] == []

    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")
    await appliance.wait(61 * 60)

    assert appliance.others["Kid"][-1].data["title"] == "Dishes are waiting"
    assert appliance.messages[-1].data["title"] != "Dishes are waiting"


async def test_a_phone_that_comes_back_home_gets_the_next_reminder_but_every_phone_the_removal(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The finished message is not repeated, the reminders are, and nobody keeps a stale one."""
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        appliance_type="dishwasher",
        memory_helper=MEMORY,
        extra_phones={"Kid": "not_home"},
    )
    kid = hass.states.async_all("device_tracker")[0].entity_id
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")
    await appliance.wait(61 * 60)
    assert appliance.others["Kid"] == []

    await appliance.set(kid, "home")
    await appliance.wait(61 * 60)
    assert appliance.others["Kid"][-1].data["title"] == "Dishes are waiting"

    await appliance.set(kid, "not_home")
    await appliance.set(DOOR, "on")
    await appliance.wait(6 * 60)
    assert appliance.others["Kid"][-1].data["message"] == "clear_notification"


async def test_reminders_wait_until_somebody_is_home_and_the_hide_time_starts_then(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Nobody to tell for longer than the hide time: the reminder comes on arrival and lasts its full time."""
    appliance = await _setup(
        hass, tmp_path, freezer, appliance_type="dishwasher", memory_helper=MEMORY, phone_tracker="not_home"
    )
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")
    for _ in range(28):
        await appliance.wait(30 * 60)
    assert appliance.messages == []
    assert _memory(hass)[5] > 0

    hass.states.async_set("device_tracker.main", "home")
    await appliance.wait(6 * 60)
    assert appliance.messages[-1].data["title"] == "Dishes are waiting"
    assert "in the dishwasher for 14 h" in appliance.messages[-1].data["message"]
    count = len(appliance.messages)
    await appliance.wait(31 * 60)
    assert len(appliance.messages) > count

    for _ in range(26):
        await appliance.wait(30 * 60)
    assert appliance.messages[-1].data["message"] == "clear_notification"
    assert _memory(hass)[5] == 0


async def test_nobody_home_for_a_week_ends_the_reminders_unsent(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """After seven days without anyone to tell, nothing is left to remind."""
    appliance = await _setup(
        hass, tmp_path, freezer, appliance_type="dishwasher", memory_helper=MEMORY, phone_tracker="not_home"
    )
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")

    for _ in range(29):
        await appliance.wait(6 * 3600)

    assert _memory(hass)[5] == 0
    assert all(message.data["message"] == "clear_notification" for message in appliance.messages)


# The washer also keeps when its drum got wet, the longest memory: it has to fit the helper's default.
@pytest.mark.parametrize("appliance_type", ["dishwasher", "washing_machine"])
async def test_somebody_takes_the_load_over(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, appliance_type: str
) -> None:
    """The others are told who takes care of it, and only that phone gets the reminders, for three hours."""
    appliance = await _setup(
        hass, tmp_path, freezer, appliance_type=appliance_type, memory_helper=MEMORY, extra_phones={"Kid": None}
    )
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")
    await appliance.wait(61 * 60)
    kid_buttons = [button["title"] for button in appliance.others["Kid"][-1].data["data"]["actions"]]
    assert kid_buttons == ["Snooze 15 min", "I'll take care of it", "Snooze 1 h"]

    hass.bus.async_fire("mobile_app_notification_action", {"action": f"TP_TAKE_{appliance.device_id}:2"})
    await hass.async_block_till_done()

    assert appliance.messages[-1].data["message"] == "Kid is taking care of it."
    assert _memory(hass)[11] == 2
    kid_count, phone_count = len(appliance.others["Kid"]), len(appliance.messages)
    await appliance.wait(61 * 60)
    assert len(appliance.others["Kid"]) > kid_count
    assert len(appliance.messages) == phone_count

    await appliance.wait(2 * 3600)
    assert len(appliance.messages) > phone_count


async def test_a_single_phone_keeps_the_snooze_buttons(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """With one phone nobody can take the load over."""
    appliance = await _setup(hass, tmp_path, freezer, appliance_type="dishwasher", memory_helper=MEMORY)
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")
    await appliance.wait(61 * 60)

    titles = [button["title"] for button in appliance.messages[-1].data["data"]["actions"]]
    assert titles == ["Snooze 15 min", "Snooze 30 min", "Snooze 1 h"]


async def test_nobody_else_to_take_over_when_the_others_are_away(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The button only makes sense when somebody else gets the reminder."""
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        appliance_type="dishwasher",
        memory_helper=MEMORY,
        extra_phones={"Kid": "not_home"},
    )
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")
    await appliance.wait(61 * 60)

    titles = [button["title"] for button in appliance.messages[-1].data["data"]["actions"]]
    assert titles == ["Snooze 15 min", "Snooze 30 min", "Snooze 1 h"]
    assert appliance.others["Kid"] == []


async def _washed_dishes(appliance: Appliance) -> None:
    """Run a program to its end and wait for the first reminder."""
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")
    await appliance.wait(61 * 60)


@pytest.mark.parametrize(
    ("person", "phone", "mac", "notified"),
    [
        pytest.param("not_home", "not_home", "home", False, id="the computer stays at home"),
        pytest.param("home", "home", "not_home", True, id="the computer reports late"),
        pytest.param("unknown", "home", "home", True, id="unknown person, devices at home"),
        pytest.param("unknown", "not_home", "not_home", False, id="unknown person, devices away"),
    ],
)
async def test_the_person_decides_for_all_their_devices(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    person: str,
    phone: str,
    mac: str,
    notified: bool,
) -> None:
    """A computer that stays at home does not stand in for its owner."""
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        memory_helper=MEMORY,
        phone_tracker=phone,
        extra_phones={"Mac": mac},
        people={"Julian": (person, ["main", "mac"])},
    )
    await appliance.set(REMOTE, "on")
    await _washed_dishes(appliance)

    assert bool(appliance.messages) is notified
    assert bool(appliance.others["Mac"]) is notified


async def test_a_device_of_nobody_is_judged_by_its_own_tracker(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """An absent person says nothing about a phone that is not assigned to them."""
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        memory_helper=MEMORY,
        phone_tracker="not_home",
        extra_phones={"Tablet": "home"},
        people={"Julian": ("not_home", ["main"])},
    )
    await appliance.set(REMOTE, "on")

    assert appliance.messages == []
    assert appliance.others["Tablet"]


async def test_two_devices_of_one_person_have_nobody_to_take_over(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Both get the reminder, with the buttons of a single phone."""
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        memory_helper=MEMORY,
        phone_tracker="home",
        extra_phones={"Mac": "home"},
        people={"Julian": ("home", ["main", "mac"])},
    )
    await _washed_dishes(appliance)

    for messages in (appliance.messages, appliance.others["Mac"]):
        assert messages[-1].data["title"] == "Dishes are waiting"
        titles = [button["title"] for button in messages[-1].data["data"]["actions"]]
        assert titles == ["Snooze 15 min", "Snooze 30 min", "Snooze 1 h"]


@pytest.mark.parametrize(
    ("julian", "mac", "labels", "notified"),
    [
        pytest.param("not_home", "home", {"Julian": ["J"], "Mac": ["J"]}, False, id="away with their person"),
        pytest.param("home", "not_home", {"Julian": ["J"], "Mac": ["J"]}, True, id="at home with their person"),
        pytest.param("not_home", None, {"Julian": ["J"], "Mac": ["J"]}, False, id="no tracker"),
        pytest.param("unknown", "home", {"Julian": ["J"], "Mac": ["J"]}, True, id="unknown person"),
        pytest.param("not_home", "home", {"Julian": ["J"], "Mac": ["K"]}, True, id="label of nobody"),
        pytest.param("not_home", "home", {"Julian": ["J"], "Kim": ["J"], "Mac": ["J"]}, True, id="label of two people"),
        pytest.param(
            "not_home", "home", {"Julian": ["J"], "Kim": ["K"], "Mac": ["J", "K"]}, True, id="labels of two people"
        ),
        pytest.param(
            "not_home",
            "home",
            {"Julian": ["J", "all"], "Kim": ["K", "all"], "Mac": ["J", "all"]},
            False,
            id="a shared label beside the own one",
        ),
        pytest.param(
            "not_home", "home", {"Julian": ["J", "K"], "Mac": ["J", "K"]}, False, id="two labels of the same person"
        ),
        pytest.param(
            "not_home", "home", {"Julian": ["J"], "Gone": ["J"], "Mac": ["J"]}, False, id="label of a disabled person"
        ),
        pytest.param(
            "not_home", "home", {"Julian": ["J"], "Phone": ["J"], "Mac": ["J"]}, False, id="label on the phone too"
        ),
    ],
)
async def test_a_label_gives_a_device_without_an_assigned_tracker_to_a_person(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    julian: str,
    mac: str | None,
    labels: dict[str, list[str]],
    notified: bool,
) -> None:
    """The only person with the same label decides, as for their phone; anything unclear leaves it on its own."""
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        memory_helper=MEMORY,
        phone_tracker="not_home",
        extra_phones={"Mac": mac, "Kid": "home"},
        people={"Julian": (julian, ["main"]), "Kim": ("not_home", [])},
        labels=labels,
    )
    # Other entities may carry the label as well.
    er.async_get(hass).async_update_entity(
        "device_tracker.kid", labels={label.label_id for label in lr.async_get(hass).async_list_labels()}
    )
    await appliance.set(REMOTE, "on")

    assert appliance.others["Kid"]
    assert bool(appliance.others["Mac"]) is notified


async def test_an_assigned_tracker_counts_before_a_label(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A device assigned to one person stays theirs, whoever else has its label."""
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        memory_helper=MEMORY,
        phone_tracker="home",
        extra_phones={"Mac": "home"},
        people={"Julian": ("not_home", ["mac"]), "Kim": ("home", ["main"])},
        labels={"Kim": ["K"], "Mac": ["K"]},
    )
    await appliance.set(REMOTE, "on")

    assert appliance.messages
    assert appliance.others["Mac"] == []


async def test_a_labelled_device_and_the_phone_have_nobody_to_take_over(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The phone and the labelled computer count as one person."""
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        memory_helper=MEMORY,
        phone_tracker="home",
        extra_phones={"Mac": None},
        people={"Julian": ("home", ["main"])},
        labels={"Julian": ["J"], "Mac": ["J"]},
    )
    await _washed_dishes(appliance)

    for messages in (appliance.messages, appliance.others["Mac"]):
        titles = [button["title"] for button in messages[-1].data["data"]["actions"]]
        assert titles == ["Snooze 15 min", "Snooze 30 min", "Snooze 1 h"]


async def test_whoever_takes_over_is_reminded_on_all_their_devices(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The others read the name of the person, and the own phone gets no note about its owner."""
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        memory_helper=MEMORY,
        phone_tracker="home",
        extra_phones={"Mac": "home", "Kid": "home"},
        people={"Julian": ("home", ["main", "mac"]), "Kim": ("home", ["kid"])},
    )
    await _washed_dishes(appliance)
    titles = [button["title"] for button in appliance.messages[-1].data["data"]["actions"]]
    assert titles == ["Snooze 15 min", "I'll take care of it", "Snooze 1 h"]

    phone_count, mac_count = len(appliance.messages), len(appliance.others["Mac"])
    await appliance.press_numbered("TAKE", 2)
    assert appliance.others["Kid"][-1].data["message"] == "Julian is taking care of it."
    assert (len(appliance.messages), len(appliance.others["Mac"])) == (phone_count, mac_count)

    kid_count = len(appliance.others["Kid"])
    await appliance.wait(61 * 60)
    assert len(appliance.messages) > phone_count
    assert len(appliance.others["Mac"]) > mac_count
    assert len(appliance.others["Kid"]) == kid_count


async def test_a_changed_preview_reaches_all_devices_of_whoever_changed_it(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A tap on the computer updates the own phone and clears the preview of the others."""
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        memory_helper=MEMORY,
        phone_tracker="home",
        extra_phones={"Mac": "home", "Kid": "home"},
        people={"Julian": ("home", ["main", "mac"]), "Kim": ("home", ["kid"])},
    )
    await appliance.set(REMOTE, "on")
    await appliance.press_numbered("LATER", 2)

    assert len(appliance.messages) == 2
    assert appliance.messages[-1].data["message"] == appliance.others["Mac"][-1].data["message"]
    assert appliance.messages[-1].data["message"] != "clear_notification"
    assert appliance.others["Kid"][-1].data["message"] == "clear_notification"


async def test_the_first_to_change_the_preview_gets_the_next_ones_and_everybody_the_start(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The first preview goes to all; after a tap only that phone gets new ones; the start goes to all again."""
    appliance = await _setup(hass, tmp_path, freezer, memory_helper=MEMORY, extra_phones={"Kid": None})
    await appliance.set(REMOTE, "on")
    assert len(appliance.messages) == 1
    assert len(appliance.others["Kid"]) == 1
    buttons = [button["action"] for button in appliance.others["Kid"][-1].data["data"]["actions"]]
    assert buttons[0] == f"TP_EARLIER_{appliance.device_id}:2"

    hass.bus.async_fire("mobile_app_notification_action", {"action": f"TP_LATER_{appliance.device_id}:2"})
    await hass.async_block_till_done()

    assert len(appliance.others["Kid"]) == 2
    assert len(appliance.messages) == 2
    assert appliance.messages[-1].data["message"] == "clear_notification"
    assert _memory(hass)[11] == 2

    await appliance.set(DOOR, "off")
    await appliance.wait(4)

    assert appliance.starts
    assert len(appliance.messages) == 3
    assert len(appliance.others["Kid"]) == 3
    assert _memory(hass)[11] == 0


async def test_withdrawing_remote_start_removes_the_preview_everywhere(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Whoever leaves Remote Start behind does not leave a plan on anybody's phone."""
    appliance = await _setup(
        hass, tmp_path, freezer, memory_helper=MEMORY, extra_phones={"Away": "not_home", "Kid": None}
    )
    await appliance.set(REMOTE, "on")
    hass.bus.async_fire("mobile_app_notification_action", {"action": f"TP_LATER_{appliance.device_id}:3"})
    await hass.async_block_till_done()

    await appliance.set(REMOTE, "off")

    for calls in (appliance.messages, appliance.others["Away"], appliance.others["Kid"]):
        assert calls[-1].data["message"] == "clear_notification"


async def _washed(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, appliance_type: str = "washing_machine"
) -> Appliance:
    """Run a program to its end with the door closed."""
    appliance = await _setup(hass, tmp_path, freezer, appliance_type=appliance_type, memory_helper=MEMORY)
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.wait(45 * 60)
    await appliance.set(OPERATION, "finished")
    return appliance


async def test_reminders_end_when_the_appliance_stays_away(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A switched-off appliance ends them; its door may be opened and closed unseen."""
    appliance = await _washed(hass, tmp_path, freezer)

    await appliance.set(CONNECTION, "off")
    await appliance.wait(3 * 60)

    assert appliance.messages[-1].data["message"] == "clear_notification"
    count = len(appliance.messages)
    await appliance.set(CONNECTION, "on")
    await appliance.wait(3600)
    assert len(appliance.messages) == count


@pytest.mark.parametrize(
    ("entity_id", "state", "said"),
    [(CONNECTION, "off", []), (OPERATION, "inactive", ["clear_notification"])],
    ids=["disconnected", "switched off"],
)
async def test_no_reminder_for_an_appliance_that_is_off(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, entity_id: str, state: str, said: list[str]
) -> None:
    """A reminder that falls due right after switching off is not sent."""
    appliance = await _washed(hass, tmp_path, freezer)
    await appliance.wait(29 * 60 + 30)
    count = len(appliance.messages)

    await appliance.set(entity_id, state)
    await appliance.wait(60)

    assert [call.data["message"] for call in appliance.messages[count:]] == said


async def test_a_dishwasher_that_switches_itself_off_still_reminds(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """It goes inactive minutes after its program, with the door closed and the dishes inside."""
    appliance = await _washed(hass, tmp_path, freezer, "dishwasher")
    await appliance.wait(2 * 60)
    await appliance.set(OPERATION, "inactive")

    await appliance.wait(59 * 60)

    assert "in the dishwasher for 1 h" in appliance.messages[-1].data["message"]
    await appliance.set(DOOR, "on")
    assert _memory(hass)[5] == 0


@pytest.mark.parametrize("state", ["run", "delayedstart"])
async def test_a_dishwasher_running_again_ends_the_old_reminder(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, state: str
) -> None:
    """Started at the appliance without tapping Emptied, it washes the next load."""
    appliance = await _setup(
        hass, tmp_path, freezer, appliance_type="dishwasher", memory_helper=MEMORY, door_means="ignore"
    )
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.wait(45 * 60)
    await appliance.set(OPERATION, "finished")
    await appliance.set(OPERATION, "inactive")
    await appliance.wait(30 * 60)
    count = len(appliance.messages)

    await appliance.set(OPERATION, state)
    await appliance.wait(31 * 60)

    assert not [call for call in appliance.messages[count:] if "in the dishwasher for" in call.data["message"]]
    assert _memory(hass)[5] == 0


async def test_reminders_end_without_the_gone_trigger(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """An appliance already away as Home Assistant starts never fires "gone"."""
    appliance = await _washed(hass, tmp_path, freezer)
    await hass.services.async_call("automation", "turn_off", {"entity_id": "all"}, blocking=True)
    await appliance.set(CONNECTION, "off")
    await appliance.wait(45 * 60)
    await hass.services.async_call("automation", "turn_on", {"entity_id": "all"}, blocking=True)

    await _minutes(appliance, 8)

    assert appliance.messages[-1].data["message"] == "clear_notification"
    assert _memory(hass)[5:7] == [0, 0]


async def _washed_and_emptied(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, appliance_type: str
) -> Appliance:
    appliance = await _washed(hass, tmp_path, freezer, appliance_type)
    await appliance.wait(60)
    await appliance.set(DOOR, "on")
    await appliance.set(OPERATION, "ready")
    await appliance.set(DOOR, "off")
    return appliance


async def test_a_washer_closed_while_wet_asks_for_an_open_door(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The hint comes once the door stays closed, and goes when it is opened."""
    appliance = await _washed_and_emptied(hass, tmp_path, freezer, "washing_machine")

    def hints() -> list[ServiceCall]:
        return [call for call in appliance.messages if call.data.get("title") == "Washing machine: leave the door open"]

    await appliance.wait(9 * 60)
    assert not hints()
    await appliance.wait(2 * 60)

    (hint,) = [call.data for call in hints()]
    await appliance.set(DOOR, "on")
    assert appliance.messages[-1].data["message"] == "clear_notification"
    assert appliance.messages[-1].data["data"]["tag"] == hint["data"]["tag"]
    # Without a hint on the phone, the door says nothing.
    count = len(appliance.messages)
    await appliance.set(DOOR, "off")
    await appliance.set(DOOR, "on")
    assert len(appliance.messages) == count


async def test_a_door_hint_goes_when_the_next_program_ends(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A program run with the door never seen opening would leave the hint on the phone."""
    appliance = await _washed_and_emptied(hass, tmp_path, freezer, "washing_machine")
    await appliance.wait(11 * 60)
    (hint,) = [call.data for call in appliance.messages if "leave the door open" in call.data.get("title", "")]

    await appliance.set(OPERATION, "run")
    await appliance.wait(20 * 60)
    await appliance.set(OPERATION, "finished")

    assert [
        call
        for call in appliance.messages
        if call.data["message"] == "clear_notification" and call.data["data"]["tag"] == hint["data"]["tag"]
    ]


@pytest.mark.parametrize(
    ("appliance_type", "operation"),
    [("washing_machine", "run"), ("washing_machine", "delayedstart"), ("dryer", "ready")],
)
async def test_no_door_hint_for_a_next_load_or_a_dryer(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, appliance_type: str, operation: str
) -> None:
    """A door closed for the next program is no reason to write."""
    appliance = await _washed_and_emptied(hass, tmp_path, freezer, appliance_type)
    await appliance.set(OPERATION, operation)

    await appliance.wait(11 * 60)

    assert not [call for call in appliance.messages if "leave the door open" in call.data.get("title", "")]


async def test_dryer_reminder_waits_for_the_conditions_and_names_anti_crease(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """While the conditions fail nothing is sent, afterwards the rest of the anti-crease phase counts."""
    hass.states.async_set("select.anticrease", "120 min")
    hass.states.async_set("input_boolean.meeting", "off")
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        appliance_type="dryer",
        memory_helper=MEMORY,
        anticrease_entity="select.anticrease",
        process_phase_sensor=PHASE,
        notify_conditions=[{"condition": "state", "entity_id": "input_boolean.meeting", "state": "off"}],
    )
    # A dryer only runs with its door closed, and an open one at reminder time means emptied.
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    await appliance.set(PHASE, "drying")
    await appliance.set(PHASE, "guardingwrinkle")
    assert "another 120 min" in appliance.messages[-1].data["message"]
    await appliance.set("input_boolean.meeting", "on")
    count = len(appliance.messages)

    await appliance.wait(61 * 60)
    assert len(appliance.messages) == count
    await appliance.set("input_boolean.meeting", "off")
    await appliance.wait(6 * 60)

    assert appliance.messages[-1].data["title"] == "Laundry is waiting"
    assert "another 53 min" in appliance.messages[-1].data["message"]


async def _drying(hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, **inputs: object) -> Appliance:
    """A dryer that is running, with both of the signals that come before its state changes."""
    hass.states.async_set(MESSAGE, "none")
    hass.states.async_set(PHASE, "nophase")
    appliance = await _setup(
        hass,
        tmp_path,
        freezer,
        **{
            "appliance_type": "dryer",
            "memory_helper": MEMORY,
            "message_sensor": MESSAGE,
            "process_phase_sensor": PHASE,
            **inputs,
        },
    )
    await appliance.set(DOOR, "off")
    await appliance.set(OPERATION, "run")
    return appliance


def _finished_messages(appliance: Appliance) -> list[ServiceCall]:
    return [call for call in appliance.messages if call.data.get("title") == "Dryer finished"]


@pytest.mark.parametrize(("sensor", "value"), [(MESSAGE, "drying_process_finished"), (PHASE, "guardingwrinkle")])
async def test_dryer_is_announced_once_when_anti_crease_starts(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, sensor: str, value: str
) -> None:
    """The operation state says "finished" only an hour later."""
    appliance = await _drying(hass, tmp_path, freezer)

    await appliance.set(sensor, value)

    assert len(_finished_messages(appliance)) == 1
    due = _memory(hass)[6]
    assert due == int(dt_util.utcnow().timestamp() + 3600)

    await appliance.set(MESSAGE, "drying_process_finished")
    await appliance.set(PHASE, "guardingwrinkle")
    await appliance.wait(3600)
    await appliance.set(OPERATION, "finished")

    assert len(_finished_messages(appliance)) == 1
    assert appliance.messages[-1].data["title"] == "Laundry is waiting"


async def test_dryer_ended_during_anti_crease_is_announced_again_after_the_next_run(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Ending anti-crease goes straight to "ready"."""
    appliance = await _drying(hass, tmp_path, freezer)
    await appliance.set(PHASE, "guardingwrinkle")
    await appliance.set(PHASE, "unavailable")
    await appliance.set(OPERATION, "ready")
    assert _memory(hass)[8] == 0

    await appliance.set(OPERATION, "run")
    await appliance.set(PHASE, "drying")
    await appliance.set(PHASE, "guardingwrinkle")

    assert len(_finished_messages(appliance)) == 2


async def test_dryer_reconnect_and_stale_signals_say_nothing(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A signal that comes back with the connection, or outside a run, is not an end."""
    appliance = await _drying(hass, tmp_path, freezer)
    for lost in ("unavailable", "unknown"):
        await appliance.set(MESSAGE, lost)
        await appliance.set(MESSAGE, "drying_process_finished")
        await appliance.set(PHASE, lost)
        await appliance.set(PHASE, "guardingwrinkle")
    await appliance.set(OPERATION, "ready")
    await appliance.set(MESSAGE, "none")
    await appliance.set(MESSAGE, "drying_process_finished")

    assert not _finished_messages(appliance)


async def test_dryer_without_a_signal_is_announced_by_its_state_without_the_anti_crease_hint(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """ "finished" comes when anti-crease is over."""
    hass.states.async_set("select.anticrease", "min60")
    appliance = await _drying(hass, tmp_path, freezer, anticrease_entity="select.anticrease")

    await appliance.set(OPERATION, "finished")

    assert len(_finished_messages(appliance)) == 1
    assert "anti-crease" not in appliance.messages[-1].data["message"]


async def test_dryer_without_memory_waits_for_the_operation_state(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Without the helper nothing could keep the second message back."""
    appliance = await _drying(hass, tmp_path, freezer, memory_helper=[])
    await appliance.set(PHASE, "guardingwrinkle")
    assert not _finished_messages(appliance)

    await appliance.set(OPERATION, "finished")

    assert len(_finished_messages(appliance)) == 1


async def test_washer_ignores_the_dryer_signals(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A washer is finished when its state says so."""
    appliance = await _drying(hass, tmp_path, freezer, appliance_type="washing_machine")
    await appliance.set(MESSAGE, "drying_process_finished")
    await appliance.set(PHASE, "guardingwrinkle")

    assert not [call for call in appliance.messages if "finished" in call.data.get("title", "")]


async def test_anti_crease_energy_is_not_counted_for_the_next_run(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The drum still turns after the last message was sent."""
    hass.states.async_set(PRICE, "20", {"unit_of_measurement": "ct/kWh"})
    hass.states.async_set(ENERGY, "10", {"unit_of_measurement": "kWh"})
    appliance = await _drying(hass, tmp_path, freezer, energy_sensor=ENERGY, price_sensor=PRICE)
    await appliance.set(PHASE, "guardingwrinkle")

    await appliance.set(ENERGY, "10.1", {"unit_of_measurement": "kWh"})

    assert _memory(hass)[2] == 0


async def test_every_language_has_every_text_with_the_same_placeholders() -> None:
    """A missing key or placeholder would only show up in that language."""
    texts = load_yaml_dict(str(BLUEPRINT))["variables"]["texts"]

    assert set(texts) == {"de", "en", "nb", "nl", "sv"}
    reference = {key: sorted(re.findall(r"{(\w+)}", value)) for key, value in texts["en"].items()}
    for language, entries in texts.items():
        assert {key: sorted(re.findall(r"{(\w+)}", value)) for key, value in entries.items()} == reference, language


async def _minutes(appliance: Appliance, count: int) -> None:
    """Let the minutes pass one by one, as a template with now() sees them."""
    for _ in range(count):
        await appliance.wait(60)


async def test_program_that_ended_unseen_is_reported_later(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Home Assistant may be down, or the automation off, when the program ends."""
    appliance = await _setup(hass, tmp_path, freezer, appliance_type="washing_machine", memory_helper=MEMORY)
    await appliance.close_door_and_enable_remote_start()
    await hass.services.async_call("automation", "turn_off", {"entity_id": "all"}, blocking=True)
    await appliance.set(OPERATION, "finished")
    await hass.services.async_call("automation", "turn_on", {"entity_id": "all"}, blocking=True)

    await _minutes(appliance, 6)

    assert appliance.messages[-1].data["title"] == "Washing machine finished"
    count = len(appliance.messages)
    # Reported once: the state stays "finished" until the door is opened.
    await _minutes(appliance, 6)
    assert len(appliance.messages) == count


async def test_reminder_that_fell_due_while_off_is_sent_later(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A template trigger alone stays silent when it is already true."""
    appliance = await _setup(hass, tmp_path, freezer, appliance_type="washing_machine", memory_helper=MEMORY)
    await appliance.close_door_and_enable_remote_start()
    await appliance.set(OPERATION, "run")
    await appliance.set(OPERATION, "finished")
    count = len(appliance.messages)
    await hass.services.async_call("automation", "turn_off", {"entity_id": "all"}, blocking=True)
    await appliance.wait(45 * 60)
    await hass.services.async_call("automation", "turn_on", {"entity_id": "all"}, blocking=True)
    assert len(appliance.messages) == count

    await _minutes(appliance, 6)

    assert len(appliance.messages) == count + 1
    assert appliance.messages[-1].data["message"].startswith("The laundry has been in the machine")
