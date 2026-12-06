"""The currency a Tibber home is billed in."""

from typing import TYPE_CHECKING

from custom_components.tibber_prices.const import get_default_currency_for_home
from homeassistant.config_entries import ConfigEntryState

if TYPE_CHECKING:
    from custom_components.tibber_prices.data import TibberPricesConfigEntry


def get_entry_currency(entry: TibberPricesConfigEntry) -> str:
    """
    Return the currency of the entry's home.

    The prices of a loaded entry carry it. Before that, the home data stored at setup does: its current price, and
    otherwise the currency Tibber bills in for the home's country.
    """
    if entry.state is ConfigEntryState.LOADED and (data := entry.runtime_data.coordinator.data):
        if currency := data.get("currency"):
            return currency
    home = entry.data.get("home_data") or {}
    current = ((home.get("currentSubscription") or {}).get("priceInfo") or {}).get("current") or {}
    return current.get("currency") or get_default_currency_for_home(home)
