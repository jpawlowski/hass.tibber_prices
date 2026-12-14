"""Logger names of the period calculation, kept at the coordinator namespace users configure."""

import logging

_NAMESPACE = "custom_components.tibber_prices.coordinator.period_handlers"


def get_logger(module_name: str, *, details: bool = False) -> logging.Logger:
    """Return the logger of one period module, or its `.details` logger."""
    name = f"{_NAMESPACE}.{module_name.rpartition('.')[2]}"
    return logging.getLogger(f"{name}.details" if details else name)
