"""The override helper for the end of the search window of a smart plug blueprint."""

from datetime import timedelta
from pathlib import Path
import shutil
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

BLUEPRINTS = Path(__file__).parents[2] / "custom_components/tibber_prices/blueprints/automation/tibber_prices"


@pytest.mark.parametrize(("override", "expected"), [(None, "06:00:00"), ("2026-01-01 05:30:00", "05:30:00")])
async def test_search_window_end_can_come_from_a_helper(
    hass: HomeAssistant, tmp_path: Path, freezer: FrozenDateTimeFactory, override: str | None, expected: str
) -> None:
    """Without a value the fixed time counts, with one its time of day."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-12-14T20:59:59+01:00")
    hass.config.config_dir = str(tmp_path)
    target = tmp_path / "blueprints" / "automation" / "tibber_prices"
    target.mkdir(parents=True)
    shutil.copy(BLUEPRINTS / "dishwasher.yaml", target)

    entry = MockConfigEntry(domain="tibber_prices", title="tibber_prices")
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create("sensor", "tibber_prices", "price", config_entry=entry)

    searches: list[dict[str, Any]] = []

    async def find_cheapest_block(call: ServiceCall) -> dict[str, Any]:
        searches.append(dict(call.data))
        return {"window_found": False}

    hass.services.async_register(
        "tibber_prices", "find_cheapest_block", find_cheapest_block, supports_response=SupportsResponse.OPTIONAL
    )
    if override:
        hass.states.async_set("input_datetime.finish_by", override)

    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "alias": "Dishwasher",
                "use_blueprint": {
                    "path": "tibber_prices/dishwasher.yaml",
                    "input": {
                        "appliance_switch": "switch.dishwasher",
                        "plan_time": "21:00:00",
                        "start_helper": "input_datetime.start",
                        "search_end_override": "input_datetime.finish_by" if override else "",
                    },
                },
            }
        },
    )
    await hass.async_block_till_done()

    freezer.tick(timedelta(seconds=2))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert searches[0]["search_end_time"] == expected
    await hass.services.async_call("automation", "turn_off", {"entity_id": "all"}, blocking=True)
