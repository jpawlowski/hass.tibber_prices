"""The series of the card: period overlays, the price, and one area per price level."""

from dataclasses import dataclass
from typing import Any, Final

from custom_components.tibber_prices.const import (
    PRICE_LEVEL_CHEAP,
    PRICE_LEVEL_EXPENSIVE,
    PRICE_LEVEL_NORMAL,
    PRICE_LEVEL_VERY_CHEAP,
    PRICE_LEVEL_VERY_EXPENSIVE,
    PRICE_RATING_HIGH,
    PRICE_RATING_LOW,
    PRICE_RATING_NORMAL,
)

from .generator import TibberPricesChartSource, chartdata_generator

LEVEL_COLORS: Final = {
    "rating_level": (
        (PRICE_RATING_LOW, "#2ecc71"),
        (PRICE_RATING_NORMAL, "#f1c40f"),
        (PRICE_RATING_HIGH, "#e74c3c"),
    ),
    "level": (
        (PRICE_LEVEL_VERY_CHEAP, "#2ecc71"),
        (PRICE_LEVEL_CHEAP, "#27ae60"),
        (PRICE_LEVEL_NORMAL, "#f1c40f"),
        (PRICE_LEVEL_EXPENSIVE, "#e67e22"),
        (PRICE_LEVEL_VERY_EXPENSIVE, "#e74c3c"),
    ),
}

BEST_PRICE_ID: Final = "best_price"
PEAK_PRICE_ID: Final = "peak_price"
PRICE_ID: Final = "price"

# A light band over the whole height, behind the prices
_OVERLAY_COLORS: Final = {BEST_PRICE_ID: "rgba(46, 204, 113, 0.15)", PEAK_PRICE_ID: "rgba(231, 76, 60, 0.15)"}


@dataclass(frozen=True, slots=True)
class TibberPricesLevelSeries:
    """A price level drawn as its own area, with the entity a tap on it opens."""

    key: str
    name: str
    color: str
    entity: str


@dataclass(frozen=True, slots=True)
class TibberPricesSeriesPlan:
    """Which series the card has, and what they are called; the same for every resolution."""

    source: TibberPricesChartSource
    level_filter: str
    """The get_chartdata field that selects a level: `level_filter` or `rating_level_filter`."""
    levels: tuple[TibberPricesLevelSeries, ...]
    price_entity: str
    price_name: str
    price_in_header: str
    """`before_now`: the last price in the chart's data; `raw`: the sensor's state, for a span after now."""
    overlays: tuple[tuple[str, str], ...]
    """(id, name) of the period overlays, best price first."""

    @property
    def has_legend(self) -> bool:
        """Whether the card shows a legend: it is there to show the peak price overlay, which starts hidden."""
        return any(overlay_id == PEAK_PRICE_ID for overlay_id, _ in self.overlays)

    @property
    def price_index(self) -> int:
        """The index of the price series, which follows the overlays."""
        return len(self.overlays)

    def build(self, resolution: str) -> list[dict[str, Any]]:
        """Return the series, overlays first so that they are drawn behind the prices."""
        series = [
            _series(
                overlay_id,
                self.price_entity,
                name,
                _OVERLAY_COLORS[overlay_id],
                chartdata_generator(self.source, resolution, {"period_filter": overlay_id}, band=True),
                yaxis_id="highlight",
                show={
                    "in_header": False,
                    "in_tooltip": False,
                    "in_legend": self.has_legend,
                    "legend_value": False,
                    **({"hidden_by_default": True} if overlay_id == PEAK_PRICE_ID else {}),
                },
            )
            for overlay_id, name in self.overlays
        ]
        series.append(
            _series(
                PRICE_ID,
                self.price_entity,
                self.price_name,
                "var(--primary-text-color)",
                chartdata_generator(self.source, resolution),
                series_type="line",
                stroke_width=1,
                show={
                    "in_header": self.price_in_header,
                    "header_stats": ["min", "avg", "max"],
                    "chart_stats": ["avg"],
                    "extremas": True,
                    "in_legend": False,
                },
            )
        )
        series.extend(
            _series(
                level.key.lower(),
                level.entity,
                level.name,
                level.color,
                chartdata_generator(
                    self.source, resolution, {self.level_filter: [level.key], "connect_segments": True}
                ),
                show={"in_header": False, "in_legend": False, "in_tooltip": False},
            )
            for level in self.levels
        )
        return series


def _series(
    series_id: str,
    entity: str,
    name: str,
    color: str,
    data_generator: str,
    *,
    show: dict[str, Any],
    series_type: str = "area",
    stroke_width: int = 0,
    yaxis_id: str = "price",
) -> dict[str, Any]:
    """Return one series; none extends past its data, which ApexCharts Card 3 does unless told not to."""
    return {
        "id": series_id,
        "entity": entity,
        "name": name,
        "type": series_type,
        "color": color,
        "stroke_width": stroke_width,
        "extend_to": False,
        "yaxis_id": yaxis_id,
        "show": show,
        "data_generator": data_generator,
    }
