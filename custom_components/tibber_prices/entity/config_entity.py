"""Base entity for the number and switch entities that override period settings."""

from homeassistant.core import callback

from .base import TibberPricesEntity


class TibberPricesConfigEntity(TibberPricesEntity):
    """
    An entity holding a setting rather than reading price data.

    Its state is its own value, so it stays available without price data and does not write its state on
    coordinator updates; it writes it itself when the value changes.
    """

    @property
    def available(self) -> bool:
        """Stay available without price data, so the setting can be changed while the Tibber API is down."""
        return True

    @callback
    def _handle_coordinator_update(self) -> None:
        """Ignore coordinator updates; nothing this entity shows comes from coordinator data."""
