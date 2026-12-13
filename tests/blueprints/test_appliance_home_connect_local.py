"""Run the Home Connect Local appliance blueprint in a real Home Assistant with faked actions."""

import asyncio
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta
from pathlib import Path
import shutil
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed, async_mock_service

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

BLUEPRINT = (
    Path(__file__).parents[2]
    / "custom_components/tibber_prices/blueprints/automation/tibber_prices/appliance_home_connect_local.yaml"
)

DOOR = "binary_sensor.dishwasher_door"
REMOTE = "binary_sensor.dishwasher_remote_start"
CONNECTION = "binary_sensor.dishwasher_connection"
OPERATION = "sensor.dishwasher_operation_state"
RUNTIME = "sensor.dishwasher_remaining"
HELPER = "input_datetime.dishwasher_override"


@pytest.fixture(autouse=True)
async def stop_automation(hass: HomeAssistant) -> AsyncGenerator[None]:
    """Cancel the pending "for" timers of the triggers when a test ends."""
    yield
    if hass.services.has_service("automation", "turn_off"):
        await hass.services.async_call("automation", "turn_off", {"entity_id": "all"}, blocking=True)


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
        self.reacts = True
        self.state_after_start = "delayedstart"
        self.price_error = False
        self.start_error: type[Exception] | None = None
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

    async def press(self, button: str) -> None:
        """Tap a button of the preview notification."""
        self.hass.bus.async_fire("mobile_app_notification_action", {"action": f"TP_{button}_{self.device_id}"})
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
    **inputs: object,
) -> Appliance:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-12-14T22:00:00+01:00")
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
            "price_unit": "ct/kWh",
            "window": {"start": start.isoformat(), "price_mean": 14.25},
            "price_comparison": {"start_now": {"price_mean": 24.25, "savings_percent": 41.2, "savings": 0.12}},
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

    hass.states.async_set(CONNECTION, "on")
    hass.states.async_set(DOOR, "on")
    hass.states.async_set(REMOTE, "off")
    hass.states.async_set(OPERATION, "ready")
    # 2.5 h, rounded up to 2 h 30 min by the price search.
    hass.states.async_set(RUNTIME, "2.42", {"unit_of_measurement": "h"})

    assert await async_setup_component(
        hass, "input_datetime", {"input_datetime": {"dishwasher_override": {"has_date": True, "has_time": True}}}
    )
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "alias": "Dishwasher",
                "use_blueprint": {
                    "path": "tibber_prices/appliance_home_connect_local.yaml",
                    "input": {
                        "appliance_device": appliance.device_id,
                        "delay_mode": "start_in",
                        "connection_sensor": CONNECTION,
                        "door_sensor": DOOR,
                        "remote_start_sensor": REMOTE,
                        "operation_state_sensor": OPERATION,
                        "runtime_sensor": RUNTIME,
                        "notify_devices": [phone_id],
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
    ("delay_mode", "seconds"),
    [("start_in", 4.5 * 3600), ("finish_in", 4.5 * 3600 + 8712 + 48)],
)
async def test_door_close_sends_the_program_with_a_delay(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, delay_mode: str, seconds: float
) -> None:
    """The delay reaches to the start of the window, or to the end of the program."""
    appliance = await _setup(hass, tmp_path, freezer, delay_mode=delay_mode, energy_kwh=1.2)

    await appliance.close_door_and_enable_remote_start()

    assert appliance.starts == [{"device_id": appliance.device_id, delay_mode: {"seconds": seconds}}]
    assert appliance.searches[-1]["duration"] == "02:30:00"
    assert appliance.searches[-1]["must_finish_by"].startswith("2026-12-15T07:00:00")
    assert appliance.searches[-1]["energy_kwh"] == 1.2
    assert appliance.searches[-1]["allow_relaxation"] is False
    assert appliance.messages[-1].data["message"] == (
        "Starts at 02:30, finished around 04:55. Average 14.2 ct/kWh instead of 24.2 when starting now "
        "(41 % cheaper, about 0.12 EUR)."
    )


async def test_remote_start_behind_a_closed_door_sends_after_the_grace_time(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """With the buttons outside, the door is closed before remote start is enabled."""
    appliance = await _setup(hass, tmp_path, freezer)
    await appliance.set(DOOR, "off")
    await appliance.wait(10)

    await appliance.set(REMOTE, "on")
    await appliance.wait(30)
    assert appliance.starts == []
    assert appliance.messages[-1].data["message"].startswith("Starts at")

    await appliance.wait(31)
    assert len(appliance.starts) == 1


async def test_no_window_starts_right_away(hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory) -> None:
    """Without a window before the deadline the program is not held back."""
    appliance = await _setup(hass, tmp_path, freezer)
    appliance.window_in = None

    await appliance.close_door_and_enable_remote_start()

    assert appliance.starts == [{"device_id": appliance.device_id}]
    assert "no longer fits before 07:00" in appliance.messages[-1].data["message"]
    assert "energy_kwh" not in appliance.searches[-1]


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
    # async_block_till_done() would wait for the script, which waits for the clock.
    for _ in range(10):
        freezer.tick(timedelta(seconds=8))
        async_fire_time_changed(hass, fire_all=True)
        for _ in range(100):
            await asyncio.sleep(0)

    assert appliance.messages[-1].data["title"] == "Dishwasher: start not confirmed"


async def test_preview_without_helper_has_no_buttons(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Enabling remote start with an open door only informs."""
    appliance = await _setup(hass, tmp_path, freezer)

    await appliance.set(REMOTE, "on")
    await appliance.wait(60)

    assert appliance.starts == []
    assert appliance.messages[-1].data["data"]["actions"] == []
    assert "Set once the door is closed." in appliance.messages[-1].data["message"]


async def test_button_pins_the_end_and_the_program_follows(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """'Finish earlier' moves the shown end by one hour and is used when the door closes."""
    appliance = await _setup(hass, tmp_path, freezer, override_helper=HELPER)
    await appliance.set(REMOTE, "on")
    assert [action["title"] for action in appliance.messages[-1].data["data"]["actions"]] == [
        "Finish earlier",
        "Finish later",
        "No delay",
    ]

    shown_end = dt_util.now() + appliance.window_in + timedelta(seconds=8712)
    await appliance.press("EARLIER")

    pinned = datetime.fromtimestamp(hass.states.get(HELPER).attributes["timestamp"], dt_util.UTC)
    assert pinned == shown_end - timedelta(hours=1)
    assert len(appliance.messages) == 2
    assert "search_end" in appliance.searches[-1]

    await appliance.set(DOOR, "off")
    await appliance.wait(4)

    start_in = appliance.starts[-1]["start_in"]["seconds"]
    assert start_in == pytest.approx(4.5 * 3600 - 3600 - 4, abs=60)
    assert hass.states.get(HELPER).attributes["timestamp"] == 946684800


async def test_no_delay_button_starts_without_option(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """'No delay' wins over the cheapest window."""
    appliance = await _setup(hass, tmp_path, freezer, override_helper=HELPER)
    await appliance.set(REMOTE, "on")

    await appliance.press("NOW")
    await appliance.set(DOOR, "off")
    await appliance.wait(4)

    assert appliance.starts == [{"device_id": appliance.device_id}]
    assert appliance.messages[-1].data["message"].startswith("Starts right away")
    assert "cheapest" not in appliance.messages[-1].data["message"]


async def test_withdrawn_remote_start_clears_the_preview(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Switching remote start off removes the notification and the pinned end."""
    appliance = await _setup(hass, tmp_path, freezer, override_helper=HELPER)
    await appliance.set(REMOTE, "on")
    await appliance.press("LATER")

    await appliance.set(REMOTE, "off")

    assert appliance.starts == []
    assert appliance.messages[-1].data["message"] == "clear_notification"
    assert hass.states.get(HELPER).attributes["timestamp"] == 946684800


@pytest.mark.parametrize(
    ("conditions", "message"),
    [
        ([], "The program has ended."),
        ([{"condition": "state", "entity_id": DOOR, "state": "off"}], "clear_notification"),
    ],
)
async def test_finished_program_is_announced_if_the_conditions_hold(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    conditions: list[dict[str, str]],
    message: str,
) -> None:
    """The last notification replaces the plan, or only removes it."""
    appliance = await _setup(hass, tmp_path, freezer, finished_conditions=conditions)
    await appliance.set(OPERATION, "run")

    await appliance.set(OPERATION, "finished")

    assert appliance.messages[-1].data["message"] == message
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
