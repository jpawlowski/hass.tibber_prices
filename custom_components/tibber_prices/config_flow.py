"""
Config flow for Tibber Prices integration.

This module serves as the entry point for Home Assistant's config flow discovery.
The actual implementation is in the config_flow_handler package.
"""

from .config_flow_handler.user_flow import TibberPricesConfigFlowHandler as ConfigFlow

__all__ = ["ConfigFlow"]
