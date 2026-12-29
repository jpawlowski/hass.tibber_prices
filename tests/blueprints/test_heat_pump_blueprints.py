"""The heat pump blueprints in a real Home Assistant."""

from pathlib import Path
import shutil

import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.tibber_prices.const import DOMAIN
from custom_components.tibber_prices.sensor.definitions import INTERVAL_LEVEL_SENSORS
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

BLUEPRINTS = Path(__file__).parents[2] / "custom_components/tibber_prices/blueprints/automation/tibber_prices"
LEVEL = "sensor.home_current_price_level"
OUTLOOK = "sensor.home_price_outlook_1h"
PERIOD = "binary_sensor.home_best_price_period"
HEAT_PUMP = "climate.heat_pump"
BOOST = 22.0
NORMAL = 20.5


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

    calls = async_mock_service(hass, "climate", "set_temperature")
    use_blueprint = {
        "path": f"tibber_prices/{blueprint}.yaml",
        "input": {"level_sensor": LEVEL, "heat_pump_entity": HEAT_PUMP, **inputs},
    }
    assert await async_setup_component(hass, "automation", {"automation": {"use_blueprint": use_blueprint}})
    await hass.async_block_till_done()
    return calls


async def _smart_boost(hass: HomeAssistant, tmp_path: Path, *, period: str = "off") -> list[ServiceCall]:
    hass.states.async_set(PERIOD, period)
    return await _setup(hass, tmp_path, "heat_pump_smart_boost", {"period_sensor": PERIOD, "trend_sensor": OUTLOOK})


async def _quarter(hass: HomeAssistant, level: str, trend_value: int | None) -> None:
    """Start a quarter hour: every sensor writes its own state, the outlook after the level."""
    hass.states.async_set(LEVEL, level)
    await hass.async_block_till_done()
    hass.states.async_set(OUTLOOK, "any", {} if trend_value is None else {"trend_value": trend_value})
    await hass.async_block_till_done()


async def test_smart_boost_waits_for_the_bottom_and_rides_the_rise(hass: HomeAssistant, tmp_path: Path) -> None:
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
        await _quarter(hass, level, trend_value)
        temperatures.append(calls[-1].data["temperature"])

    assert temperatures == [NORMAL, NORMAL, NORMAL, BOOST, BOOST, BOOST, NORMAL]


@pytest.mark.parametrize(
    ("level", "trend_value", "period", "expected"),
    [
        pytest.param("cheap", 0, "off", BOOST, id="cheap and stable"),
        pytest.param("cheap", None, "off", BOOST, id="cheap without an outlook"),
        pytest.param("cheap", -1, "on", BOOST, id="period while prices fall"),
        pytest.param("expensive", 2, "on", BOOST, id="period at any level"),
        pytest.param("expensive", 2, "off", NORMAL, id="rising but not cheap"),
        pytest.param("unavailable", 0, "off", NORMAL, id="level unavailable"),
    ],
)
async def test_smart_boost_condition(
    hass: HomeAssistant, tmp_path: Path, level: str, trend_value: int | None, period: str, expected: float
) -> None:
    """A best price period always boosts, outside it the price has to be cheap and must not fall."""
    calls = await _smart_boost(hass, tmp_path, period=period)

    await _quarter(hass, level, trend_value)

    assert calls[-1].data["temperature"] == expected


async def test_price_level_sets_a_temperature_for_every_level(hass: HomeAssistant, tmp_path: Path) -> None:
    """Every state the price level sensor can have leads to its own temperature."""
    calls = await _setup(hass, tmp_path, "heat_pump_price_level", {})
    levels = INTERVAL_LEVEL_SENSORS[0].options
    assert levels is not None

    temperatures = {}
    for level in levels:
        await _quarter(hass, level, 0)
        temperatures[level] = calls[-1].data["temperature"]

    assert temperatures == {
        "very_cheap": 23.0,
        "cheap": 22.0,
        "normal": 20.5,
        "expensive": 19.0,
        "very_expensive": 18.0,
    }
