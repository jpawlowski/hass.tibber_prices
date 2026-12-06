"""Base entities shared by every platform of the integration."""

from .base import TibberPricesEntity
from .config_entity import TibberPricesConfigEntity

__all__ = ["TibberPricesConfigEntity", "TibberPricesEntity"]
