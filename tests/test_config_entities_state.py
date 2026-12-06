"""The runtime setting entities write their state when their value changes, not on coordinator updates."""

from unittest.mock import AsyncMock, Mock, patch

import pytest

from custom_components.tibber_prices.number.core import TibberPricesConfigNumber
from custom_components.tibber_prices.number.definitions import NUMBER_ENTITY_DESCRIPTIONS
from custom_components.tibber_prices.switch.core import TibberPricesConfigSwitch
from custom_components.tibber_prices.switch.definitions import SWITCH_ENTITY_DESCRIPTIONS


def _coordinator() -> Mock:
    coordinator = Mock()
    coordinator.hass.config.language = "en"
    coordinator.config_entry.unique_id = "user-123"
    coordinator.config_entry.entry_id = "01JENTRYID"
    coordinator.config_entry.data = {}
    coordinator.data = None
    coordinator.async_handle_config_override_update = AsyncMock()
    return coordinator


@pytest.mark.unit
def test_coordinator_updates_do_not_write_state() -> None:
    """A coordinator update leaves the setting entities alone."""
    coordinator = _coordinator()
    entities = (
        TibberPricesConfigNumber(coordinator, NUMBER_ENTITY_DESCRIPTIONS[0]),
        TibberPricesConfigSwitch(coordinator, SWITCH_ENTITY_DESCRIPTIONS[0]),
    )

    for entity in entities:
        with patch.object(entity, "async_write_ha_state") as write:
            entity._handle_coordinator_update()  # noqa: SLF001
        write.assert_not_called()


@pytest.mark.unit
async def test_number_writes_its_state_when_set_without_price_data() -> None:
    """Setting a number writes its state even when there is no price data to re-transform."""
    number = TibberPricesConfigNumber(_coordinator(), NUMBER_ENTITY_DESCRIPTIONS[0])

    with patch.object(number, "async_write_ha_state") as write:
        await number.async_set_native_value(12.0)

    write.assert_called_once()
    assert number.native_value == 12.0


@pytest.mark.unit
async def test_switch_writes_its_state_when_turned_on_without_price_data() -> None:
    """Turning a switch on writes its state even when there is no price data to re-transform."""
    switch = TibberPricesConfigSwitch(_coordinator(), SWITCH_ENTITY_DESCRIPTIONS[0])

    with patch.object(switch, "async_write_ha_state") as write:
        await switch.async_turn_on()

    write.assert_called_once()
    assert switch.is_on is True
