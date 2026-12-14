"""Selectors shared by the option step schemas."""

from homeassistant.helpers.selector import NumberSelector, NumberSelectorConfig, NumberSelectorMode


def slider(minimum: float, maximum: float, step: float = 1, unit: str | None = None) -> NumberSelector:
    """Return a slider, with a unit only when one is given."""
    config = NumberSelectorConfig(min=minimum, max=maximum, step=step, mode=NumberSelectorMode.SLIDER)
    if unit is not None:
        config["unit_of_measurement"] = unit
    return NumberSelector(config)
