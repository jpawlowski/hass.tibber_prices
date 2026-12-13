"""
ApexCharts YAML generation service handler.

`tibber_prices.get_apexcharts_yaml` returns an ApexCharts card (3.0.0 or later) that draws the
prices of one home: an area per price level, the best and peak price periods behind them, the
price itself with its average and extremes. The card is built in the `apexcharts` package.

Service: tibber_prices.get_apexcharts_yaml
Response: the card's configuration
"""

from typing import TYPE_CHECKING, Any, Final

import probatio

from custom_components.tibber_prices.const import TRANSLATION_LANGUAGES
from homeassistant.helpers import config_validation as cv

from .apexcharts import async_build_apexcharts_card
from .apexcharts.views import SWITCHABLE

if TYPE_CHECKING:
    from homeassistant.core import ServiceCall

APEXCHARTS_YAML_SERVICE_NAME: Final = "get_apexcharts_yaml"

APEXCHARTS_SERVICE_SCHEMA = probatio.Schema(
    {
        probatio.Optional("entry_id", default=""): cv.string,
        probatio.Optional("view_id", default=""): cv.string,
        probatio.Optional("day"): probatio.In(
            ["yesterday", "today", "tomorrow", "rolling_window", "rolling_window_autozoom", SWITCHABLE]
        ),
        probatio.Optional("level_type", default="rating_level"): probatio.In(["rating_level", "level"]),
        probatio.Optional("resolution", default="interval"): probatio.In(["interval", "hourly", SWITCHABLE]),
        probatio.Optional("price_source", default="total"): probatio.In(["total", "energy", "tax"]),
        probatio.Optional("highlight_best_price", default=True): cv.boolean,
        probatio.Optional("highlight_peak_price", default=False): cv.boolean,
        probatio.Optional("language"): probatio.In(TRANSLATION_LANGUAGES),
    }
)


async def handle_apexcharts_yaml(call: ServiceCall) -> dict[str, Any]:
    """Return the ApexCharts card for the service data; see services.yaml for the fields."""
    return await async_build_apexcharts_card(call.hass, call.data)
