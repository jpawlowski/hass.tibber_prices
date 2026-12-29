"""The heat pump blueprints in a real Home Assistant."""

import asyncio
from collections.abc import Callable
from datetime import timedelta
from itertools import permutations, product
from pathlib import Path
import shutil
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed, async_mock_service

from custom_components.tibber_prices.const import DOMAIN
from custom_components.tibber_prices.sensor.definitions import INTERVAL_LEVEL_SENSORS
from homeassistant.core import CoreState, HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

BLUEPRINTS = Path(__file__).parents[2] / "custom_components/tibber_prices/blueprints/automation/tibber_prices"
LEVEL = "sensor.home_current_price_level"
OUTLOOK = "sensor.home_price_outlook_1h"
PERIOD = "binary_sensor.home_best_price_period"
HEAT_PUMP = "climate.heat_pump"
BOOST = 22.0
NORMAL = 20.5


def _use_blueprint(blueprint: str, inputs: dict[str, object]) -> dict[str, object]:
    return {
        "path": f"tibber_prices/{blueprint}.yaml",
        "input": {"level_sensor": LEVEL, "heat_pump_entity": HEAT_PUMP, **inputs},
    }


def _smart_boost_inputs(**inputs: object) -> dict[str, object]:
    return {"period_sensor": PERIOD, "trend_sensor": OUTLOOK, "notify_service": "notify.phone", **inputs}


async def _setup(hass: HomeAssistant, tmp_path: Path, blueprint: str, inputs: dict[str, object]) -> list[ServiceCall]:
    """Run the blueprint and return the list its calls to the heat pump are added to."""
    # The blueprints stop unless integration_entities() finds something; for unloaded entities it matches the title.
    entry = MockConfigEntry(domain=DOMAIN, title=DOMAIN)
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        "sensor", DOMAIN, "level", suggested_object_id="home_current_price_level", config_entry=entry
    )

    hass.config.config_dir = str(tmp_path)
    target = tmp_path / "blueprints" / "automation" / "tibber_prices"
    target.mkdir(parents=True)
    shutil.copy(BLUEPRINTS / f"{blueprint}.yaml", target)

    # A test that needs a heat pump that answers has registered it already.
    calls = []
    if not hass.services.has_service("climate", "set_temperature"):
        calls = async_mock_service(hass, "climate", "set_temperature")
    config = {"automation": {"use_blueprint": _use_blueprint(blueprint, inputs)}}
    assert await async_setup_component(hass, "automation", config)
    await hass.async_block_till_done()
    return calls


async def _smart_boost(
    hass: HomeAssistant, tmp_path: Path, *, period: str = "off", **inputs: object
) -> list[ServiceCall]:
    hass.states.async_set(PERIOD, period)
    return await _setup(hass, tmp_path, "heat_pump_smart_boost", _smart_boost_inputs(**inputs))


async def _pass(hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: int) -> None:
    """Let time pass; async_block_till_done() would wait for an automation that waits for the clock."""
    for _ in range(seconds):
        for _ in range(30):
            await asyncio.sleep(0)
        freezer.tick(timedelta(seconds=1))
        async_fire_time_changed(hass)
    for _ in range(30):
        await asyncio.sleep(0)


async def _quarter(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    level: str,
    trend_value: int | None,
    *,
    period: str | None = None,
) -> None:
    """Start a quarter hour: every sensor writes its own state, one after the other."""
    states: list[tuple[str, str, dict[str, object]]] = [
        (LEVEL, level, {"quarter": str(freezer())}),
        (OUTLOOK, "any", {} if trend_value is None else {"trend_value": trend_value}),
    ]
    if period:
        states.append((PERIOD, period, {}))
    for entity_id, state, attributes in states:
        hass.states.async_set(entity_id, state, attributes)
        for _ in range(30):
            await asyncio.sleep(0)
    await _pass(hass, freezer, 30)


class HeatPump:
    """A heat pump that shows what it makes of the target it is set to, by default the target itself."""

    def __init__(self, hass: HomeAssistant, shows: Callable[[float], float | None] = float) -> None:
        """Register the services the automation calls."""
        self.hass = hass
        self.shows = shows
        self.targets: list[float] = []
        self.messages: list[str] = []
        self.report(NORMAL)
        hass.services.async_register("climate", "set_temperature", self.set_temperature)
        hass.services.async_register("notify", "phone", self.notify)

    def report(self, temperature: float | None) -> None:
        """Show a target temperature."""
        self.hass.states.async_set(HEAT_PUMP, "heat", {"temperature": temperature})

    async def set_temperature(self, call: ServiceCall) -> None:
        """Take a target temperature."""
        target = call.data["temperature"]
        self.targets.append(target)
        self.report(self.shows(target))

    async def notify(self, call: ServiceCall) -> None:
        """Take a message."""
        assert "  " not in call.data["message"]
        self.messages.append("boost" if "Boost" in call.data["title"] else "normal")


async def test_smart_boost_waits_for_the_bottom_and_rides_the_rise(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Without a best price period the boost runs from the bottom of a V until prices are no longer cheap."""
    calls = await _smart_boost(hass, tmp_path)

    temperatures = []
    for level, trend_value in (
        ("normal", -2),
        ("cheap", -2),
        ("very_cheap", -1),
        ("very_cheap", 1),
        ("very_cheap", 2),
        ("cheap", 2),
        ("normal", 2),
    ):
        calls.clear()
        await _quarter(hass, freezer, level, trend_value)
        temperatures.append({call.data["temperature"] for call in calls})

    assert temperatures == [{NORMAL}, {NORMAL}, {NORMAL}, {BOOST}, {BOOST}, {BOOST}, {NORMAL}]


@pytest.mark.parametrize(
    ("level", "trend_value", "period", "expected"),
    [
        pytest.param("cheap", 0, "off", BOOST, id="cheap and stable"),
        pytest.param("cheap", None, "off", BOOST, id="cheap without an outlook"),
        pytest.param("cheap", -1, "on", BOOST, id="period while prices fall"),
        pytest.param("expensive", 2, "on", BOOST, id="period at any level"),
        pytest.param("expensive", 2, "off", NORMAL, id="rising but not cheap"),
    ],
)
async def test_smart_boost_condition(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    level: str,
    trend_value: int | None,
    period: str,
    expected: float,
) -> None:
    """A best price period always boosts, outside it the price has to be cheap and must not fall."""
    calls = await _smart_boost(hass, tmp_path, period=period)

    await _quarter(hass, freezer, level, trend_value)

    assert {call.data["temperature"] for call in calls} == {expected}


HEAT_PUMPS = [
    pytest.param(float, id="takes the target"),
    pytest.param(round, id="rounds"),
    pytest.param(lambda _target: 21.0, id="ignores the target"),
    pytest.param(lambda _target: None, id="shows no target"),
]


@pytest.mark.parametrize("shows", HEAT_PUMPS)
async def test_smart_boost_tells_every_start_and_end_once(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, shows: Callable[[float], float | None]
) -> None:
    """A message for each change, whatever the heat pump makes of it, and none while nothing changes."""
    pump = HeatPump(hass, shows)
    await _smart_boost(hass, tmp_path, notify_service="notify.phone")

    sent = []
    for period, level, trend_value in (
        ("off", "normal", 0),
        ("on", "cheap", -1),
        ("off", "cheap", 1),
        ("off", "normal", 1),
        ("off", "cheap", 1),
        ("off", "cheap", 2),
        ("off", "cheap", -1),
    ):
        pump.messages.clear()
        await _quarter(hass, freezer, level, trend_value, period=period)
        sent.append([*pump.messages])

    assert sent == [[], ["boost"], [], ["normal"], ["boost"], [], ["normal"]]


def _boosts(period: str, level: str, trend_value: int) -> bool:
    return period == "on" or (level == "cheap" and trend_value >= 0)


@pytest.mark.parametrize(
    ("shows", "gap"),
    [
        *(pytest.param(*pump.values, 1, id=f"{pump.id}, 1 s apart") for pump in HEAT_PUMPS),
        pytest.param(float, 0, id="at once"),
        pytest.param(float, 2, id="2 s apart"),
    ],
)
async def test_smart_boost_whatever_changes_first(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    shows: Callable[[float], float | None],
    gap: int,
) -> None:
    """From every combination of the sensors to every other, in every order: one message per real change."""
    pump = HeatPump(hass, shows)
    await _smart_boost(hass, tmp_path, notify_service="notify.phone")
    sensors = (PERIOD, LEVEL, OUTLOOK)
    combinations = list(product(("on", "off"), ("cheap", "normal"), (-1, 1)))

    def write(entity_id: str, value: str | int) -> None:
        if entity_id == OUTLOOK:
            hass.states.async_set(entity_id, "any", {"trend_value": value})
        else:
            hass.states.async_set(entity_id, str(value))

    async def settle() -> None:
        for _ in range(4):
            freezer.tick(timedelta(seconds=6))
            async_fire_time_changed(hass)
            for _ in range(30):
                await asyncio.sleep(0)

    wrong = []
    for before, after in permutations(combinations, 2):
        changes = [(sensor, new) for sensor, old, new in zip(sensors, before, after, strict=True) if old != new]
        for order in permutations(changes):
            for sensor, value in zip(sensors, before, strict=True):
                write(sensor, value)
            await settle()
            pump.messages.clear()
            del pump.targets[:-1]

            for entity_id, value in order:
                write(entity_id, value)
                await _pass(hass, freezer, gap)
            await settle()

            was_boosting, boosting = _boosts(*before), _boosts(*after)
            messages = [] if was_boosting == boosting else ["boost" if boosting else "normal"]
            target = BOOST if boosting else NORMAL
            if pump.messages != messages or set(pump.targets[1:]) - {target} or pump.targets[-1] != target:
                wrong.append((before, order, pump.messages.copy(), pump.targets.copy()))

    assert wrong == []


async def test_smart_boost_survives_a_phone_and_a_heat_pump_that_fail(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The other phones still get the message, and the next quarter hour does not need it any more."""
    pump = HeatPump(hass)
    await _smart_boost(hass, tmp_path, notify_service="notify.broken, notify.phone")
    await _quarter(hass, freezer, "normal", 1)

    async def fail(_call: ServiceCall) -> None:
        raise HomeAssistantError("unreachable")

    hass.services.async_register("notify", "broken", fail)
    hass.services.async_register("climate", "set_temperature", fail)

    await _quarter(hass, freezer, "cheap", 1)

    assert pump.messages == ["boost"]


async def test_smart_boost_takes_back_a_target_changed_by_hand(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The next quarter hour sets the target again."""
    pump = HeatPump(hass)
    await _smart_boost(hass, tmp_path)
    await _quarter(hass, freezer, "cheap", 1)
    pump.targets.clear()

    pump.report(18)
    await _quarter(hass, freezer, "cheap", 1)

    assert set(pump.targets) == {BOOST}


async def test_smart_boost_finishes_a_message_when_a_sensor_changes_meanwhile(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A change while the first phone is slow neither loses the message to the second one nor the change."""
    pump = HeatPump(hass)

    async def slow_phone(_call: ServiceCall) -> None:
        if hass.states.get(LEVEL).state == "cheap":
            hass.states.async_set(LEVEL, "normal")
        for _ in range(20):
            await asyncio.sleep(0)

    hass.services.async_register("notify", "slow", slow_phone)
    await _smart_boost(hass, tmp_path, notify_service="notify.slow, notify.phone")
    await _quarter(hass, freezer, "normal", 1)
    pump.messages.clear()

    await _quarter(hass, freezer, "cheap", 1)

    assert pump.messages == ["boost", "normal"]
    assert pump.targets[-1] == NORMAL


async def test_smart_boost_uses_the_helper_as_it_is_when_it_acts(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """A helper changed just after the sensors counts already."""
    helper = "input_number.boost"
    hass.states.async_set(helper, "22")
    calls = await _smart_boost(hass, tmp_path, boost_temperature_override=helper)

    hass.states.async_set(OUTLOOK, "any", {"trend_value": 1})
    hass.states.async_set(LEVEL, "cheap")
    for _ in range(30):
        await asyncio.sleep(0)
    hass.states.async_set(helper, "24")
    await _pass(hass, freezer, 30)

    assert {call.data["temperature"] for call in calls} == {24.0}


def _sensors(hass: HomeAssistant, level: str, trend_value: int | None, period: str) -> None:
    hass.states.async_set(LEVEL, level)
    hass.states.async_set(OUTLOOK, "any", {} if trend_value is None else {"trend_value": trend_value})
    hass.states.async_set(PERIOD, period)


STARTS = [
    pytest.param("cheap", 1, "off", BOOST, id="cheap"),
    pytest.param("cheap", -1, "on", BOOST, id="period"),
    pytest.param("cheap", -1, "off", NORMAL, id="cheap but falling"),
    pytest.param("normal", 1, "off", NORMAL, id="normal"),
]


@pytest.mark.parametrize("ready", [True, False], ids=["sensors there first", "sensors later"])
@pytest.mark.parametrize(("level", "trend_value", "period", "expected"), STARTS)
async def test_smart_boost_after_a_restart_sets_the_temperature_silently(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    level: str,
    trend_value: int,
    period: str,
    expected: float,
    ready: bool,
) -> None:
    """The first run finds out how things stand, which is no start and no end of the boost."""
    pump = HeatPump(hass)
    hass.set_state(CoreState.not_running)
    await _smart_boost(hass, tmp_path, period="unavailable", notify_service="notify.phone")
    _sensors(hass, "unavailable", None, "unavailable")
    if ready:
        _sensors(hass, level, trend_value, period)

    await hass.async_start()
    await _pass(hass, freezer, 40)
    if not ready:
        assert pump.targets == []
        _sensors(hass, level, trend_value, period)
        await _pass(hass, freezer, 40)

    assert set(pump.targets) == {expected}
    assert pump.messages == []


@pytest.mark.parametrize(("level", "trend_value", "period", "expected"), STARTS)
async def test_smart_boost_after_reloading_automations_sets_the_temperature_silently(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    level: str,
    trend_value: int,
    period: str,
    expected: float,
) -> None:
    """An automation that was just set up again does not wait for the next quarter hour."""
    pump = HeatPump(hass)
    _sensors(hass, level, trend_value, period)
    await _smart_boost(hass, tmp_path, period=period, notify_service="notify.phone")
    config = {"automation": {"use_blueprint": _use_blueprint("heat_pump_smart_boost", _smart_boost_inputs())}}

    with patch("homeassistant.config.async_hass_config_yaml", return_value=config):
        await hass.services.async_call("automation", "reload", blocking=True)
    await _pass(hass, freezer, 40)

    assert set(pump.targets) == {expected}
    assert pump.messages == []


async def test_smart_boost_keeps_the_temperature_while_the_integration_reloads(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Sensors that are gone for a moment neither end the boost nor start it again."""
    pump = HeatPump(hass)
    await _smart_boost(hass, tmp_path)
    await _quarter(hass, freezer, "cheap", 1)
    pump.targets.clear()

    _sensors(hass, "unavailable", None, "unavailable")
    await _pass(hass, freezer, 60)
    _sensors(hass, "cheap", 1, "off")
    await _pass(hass, freezer, 40)

    assert set(pump.targets) == {BOOST}
    assert pump.messages == []


async def test_smart_boost_tells_a_change_it_finds_after_a_reload_of_the_integration(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The run that waits for the sensors still knows that it was boosting."""
    pump = HeatPump(hass)
    await _smart_boost(hass, tmp_path, notify_service="notify.phone")
    await _quarter(hass, freezer, "normal", 1)
    await _quarter(hass, freezer, "cheap", 1)
    pump.messages.clear()

    _sensors(hass, "unavailable", None, "unavailable")
    await _pass(hass, freezer, 60)
    _sensors(hass, "normal", 1, "off")
    await _pass(hass, freezer, 40)

    assert pump.targets[-1] == NORMAL
    assert pump.messages == ["normal"]


@pytest.mark.parametrize("gone_after", [1, 3, 4])
async def test_smart_boost_goes_on_when_a_reload_begins_right_after_a_quarter_hour(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, gone_after: int
) -> None:
    """Sensors that go while the run waits for them to settle are waited for again."""
    pump = HeatPump(hass)
    await _smart_boost(hass, tmp_path, notify_service="notify.phone")
    await _quarter(hass, freezer, "normal", 1)
    await _quarter(hass, freezer, "cheap", 1)
    pump.targets.clear()
    pump.messages.clear()

    hass.states.async_set(LEVEL, "cheap", {"quarter": "next"})
    await _pass(hass, freezer, gone_after)
    _sensors(hass, "unavailable", None, "unavailable")
    await _pass(hass, freezer, 10)
    _sensors(hass, "cheap", 1, "off")
    await _pass(hass, freezer, 40)

    assert set(pump.targets) == {BOOST}
    assert pump.messages == []


async def test_smart_boost_waits_five_minutes_in_all_for_sensors_that_come_and_go(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Sensors that never stay long enough do not keep the boost on for good."""
    pump = HeatPump(hass)
    await _smart_boost(hass, tmp_path)
    await _quarter(hass, freezer, "cheap", 1)
    pump.targets.clear()

    for _ in range(28):
        _sensors(hass, "unavailable", None, "unavailable")
        await _pass(hass, freezer, 8)
        _sensors(hass, "cheap", 1, "off")
        await _pass(hass, freezer, 2)
    assert pump.targets == []

    _sensors(hass, "unavailable", None, "unavailable")
    await _pass(hass, freezer, 40)

    assert pump.targets[-1] == NORMAL


@pytest.mark.parametrize("hanging", ["climate.set_temperature", "notify.phone"])
async def test_smart_boost_gets_past_a_call_that_never_returns(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, hanging: str
) -> None:
    """The call holds up neither the other one nor the next quarter hour, and the log names the heat pump."""
    pump = HeatPump(hass)
    log = async_mock_service(hass, "system_log", "write")
    await _smart_boost(hass, tmp_path, notify_service="notify.phone")
    await _quarter(hass, freezer, "normal", 1)
    pump.targets.clear()

    async def hang(_call: ServiceCall) -> None:
        await asyncio.Event().wait()

    hass.services.async_register(*hanging.split("."), hang)
    await _quarter(hass, freezer, "cheap", 1)
    assert pump.targets == ([] if hanging.startswith("climate") else [BOOST])
    assert pump.messages == (["boost"] if hanging.startswith("climate") else [])
    assert log == []

    hass.services.async_register("climate", "set_temperature", pump.set_temperature)
    hass.services.async_register("notify", "phone", pump.notify)
    pump.messages.clear()
    freezer.tick(timedelta(minutes=14))
    async_fire_time_changed(hass)
    await _quarter(hass, freezer, "normal", 1)

    assert pump.targets[-1] == NORMAL
    assert pump.messages == ["normal"]
    assert [call.data["level"] for call in log] == ["warning"]
    assert HEAT_PUMP in log[0].data["message"]

    await _quarter(hass, freezer, "normal", 1)
    assert len(log) == 1


async def test_smart_boost_returns_to_normal_when_the_sensors_stay_away(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Without prices the boost must not go on for good."""
    pump = HeatPump(hass)
    await _smart_boost(hass, tmp_path)
    await _quarter(hass, freezer, "cheap", 1)

    _sensors(hass, "unavailable", None, "unavailable")
    await _pass(hass, freezer, 400)

    assert pump.targets[-1] == NORMAL


async def test_price_level_sets_a_temperature_for_every_level(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """Every state the price level sensor can have leads to its own temperature."""
    calls = await _setup(hass, tmp_path, "heat_pump_price_level", {})
    levels = INTERVAL_LEVEL_SENSORS[0].options
    assert levels is not None

    temperatures = {}
    for level in levels:
        await _quarter(hass, freezer, level, 0)
        temperatures[level] = calls[-1].data["temperature"]

    assert temperatures == {
        "very_cheap": 23.0,
        "cheap": 22.0,
        "normal": 20.5,
        "expensive": 19.0,
        "very_expensive": 18.0,
    }


async def test_price_level_tells_only_when_the_level_changes(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """The level sensor updates every quarter hour, a message about the same level again is noise."""
    messages = async_mock_service(hass, "notify", "phone")
    await _setup(hass, tmp_path, "heat_pump_price_level", {"notify_service": "notify.phone"})

    sent = []
    for level in ("normal", "cheap", "cheap", "unavailable", "cheap", "expensive"):
        messages.clear()
        await _quarter(hass, freezer, level, 0)
        sent.append(len(messages))

    assert sent == [0, 1, 0, 0, 0, 1]


async def test_price_level_tells_the_other_phones_when_one_fails(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory
) -> None:
    """One unreachable phone does not end the run."""

    async def fail(_call: ServiceCall) -> None:
        raise HomeAssistantError("unreachable")

    hass.services.async_register("notify", "broken", fail)
    messages = async_mock_service(hass, "notify", "phone")
    await _setup(hass, tmp_path, "heat_pump_price_level", {"notify_service": "notify.broken, notify.phone"})

    await _quarter(hass, freezer, "normal", 0)
    await _quarter(hass, freezer, "cheap", 0)

    assert len(messages) == 1
