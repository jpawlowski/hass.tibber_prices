"""
The ApexCharts card that get_apexcharts_yaml and get_dashboard_yaml generate.

The card fetches its data in the browser: every series runs a data_generator that calls
get_chartdata, so the card shows the integration's data, never the recorder's history.
What changes with the state of Home Assistant (whether tomorrow's prices are in, the axis
range of the Chart Metadata sensor, the end of the outlook) is `[[[ ]]]` code that
ApexCharts Card 3.0.0 runs again when an entity it reads changes.

- generator: the data_generator code (a get_chartdata call)
- series: the series of one resolution (overlays, the price, one per level)
- scripts: the `[[[ ]]]` code (tooltip, midnight line, rolling span, axis range)
- views: span and range selector for the day asked for
- notifications: the custom cards the YAML needs, and what the user is told about them
- card: the card assembled from these
"""

from .card import async_build_apexcharts_card
from .notifications import CUSTOM_CARDS, check_custom_cards_installed
from .views import SWITCHABLE

__all__ = ["CUSTOM_CARDS", "SWITCHABLE", "async_build_apexcharts_card", "check_custom_cards_installed"]
