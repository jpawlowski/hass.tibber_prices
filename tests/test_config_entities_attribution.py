"""The runtime setting entities name their data source like every other entity of the integration."""

from unittest.mock import Mock

import pytest

from custom_components.tibber_prices.const import ATTRIBUTION
from custom_components.tibber_prices.entity import TibberPricesEntity
from custom_components.tibber_prices.number.core import TibberPricesConfigNumber
from custom_components.tibber_prices.number.definitions import NUMBER_ENTITY_DESCRIPTIONS
from custom_components.tibber_prices.switch.core import TibberPricesConfigSwitch
from custom_components.tibber_prices.switch.definitions import SWITCH_ENTITY_DESCRIPTIONS
from homeassistant.helpers.entity import EntityDescription


def _coordinator() -> Mock:
    coordinator = Mock()
    coordinator.hass.config.language = "en"
    coordinator.config_entry.unique_id = "user-123"
    coordinator.config_entry.entry_id = "01JENTRYID"
    coordinator.config_entry.data = {}
    coordinator.data = None
    return coordinator


@pytest.mark.unit
def test_number_and_switch_carry_the_same_attribution_as_the_sensors() -> None:
    """Number and switch entities show the attribution the sensors show."""
    coordinator = _coordinator()

    number = TibberPricesConfigNumber(coordinator, NUMBER_ENTITY_DESCRIPTIONS[0])
    switch = TibberPricesConfigSwitch(coordinator, SWITCH_ENTITY_DESCRIPTIONS[0])
    sensor_like = TibberPricesEntity(coordinator, EntityDescription(key="sensor_like"))

    assert number.attribution == sensor_like.attribution == ATTRIBUTION
    assert switch.attribution == sensor_like.attribution
