"""What the card shows of the time axis for the `day` asked for."""

from dataclasses import dataclass, field, replace
from typing import Any, Final

from . import scripts
from .series import PRICE_ID

SWITCHABLE: Final = "switchable"


@dataclass(frozen=True, slots=True)
class TibberPricesView:
    """One period of the time axis: its span, the days it fetches, its midnight line."""

    span: dict[str, Any]
    graph_span: str = "24h"
    days: tuple[str, ...] = ()
    """The days to fetch; empty: get_chartdata's rolling window."""
    midnight: str | None = None
    """`[[[ ]]]` code giving the time of the midnight inside the span, where there is one."""
    presets: list[dict[str, Any]] = field(default_factory=list)
    """Range selector presets, for a card that switches between periods."""
    skip: str | None = None
    """`[[[ ]]]` code that passes over this view's preset while it has no data."""
    ahead: bool = False
    """The span lies after now, so the chart's data holds no current price for the header."""

    @property
    def scaled_by_metadata(self) -> bool:
        """Whether the price axis takes its range from the Chart Metadata sensor (several days)."""
        return not self.days or len(self.days) > 1

    @property
    def annotations(self) -> dict[str, Any]:
        """The view's ApexCharts annotations: the vertical line at midnight, where there is one."""
        lines = [{"x": self.midnight, "strokeDashArray": 0, "borderColor": "var(--divider-color)"}]
        return {"xaxis": lines if self.midnight else []}

    def preset(self, name: str, label: str, ahead_header: str) -> dict[str, Any]:
        """Return the range selector preset that switches the card to this view."""
        preset: dict[str, Any] = {
            "name": name,
            "label": label,
            "config": {
                "span": self.span,
                "graph_span": self.graph_span,
                "apex_config": {"annotations": self.annotations},
            },
        }
        if self.skip:
            preset["skip"] = self.skip
        if self.ahead:
            preset["config"]["series"] = [{"id": PRICE_ID, "show": {"in_header": ahead_header}}]
        return preset


def build_view(
    day: str | None,
    *,
    tomorrow_entity: str | None,
    clock_entity: str,
    labels: dict[str, str],
    ahead_header: str,
) -> TibberPricesView:
    """
    Return the view of a `day` (None: the rolling window).

    The rolling views need the entity that says whether tomorrow's prices are in; without it
    they fall back to fixed spans: today and tomorrow, or today alone. `ahead_header` is what the
    header shows of the price in a view that lies after now.
    """
    if day in ("yesterday", "today", "tomorrow"):
        offset = {"yesterday": "-1d", "today": None, "tomorrow": "+1d"}[day]
        return TibberPricesView(
            span={"start": "day", **({"offset": offset} if offset else {})}, days=(day,), ahead=day == "tomorrow"
        )
    if tomorrow_entity is None:
        if day == "rolling_window_autozoom":
            return TibberPricesView(span={"start": "day"})
        return TibberPricesView(
            span={"end": "day", "offset": "+1d"}, graph_span="48h", midnight=scripts.midnight(clock_entity)
        )
    outlook = TibberPricesView(
        span={"start": "minute", "offset": "-120min"},
        graph_span=scripts.outlook_span(tomorrow_entity, clock_entity),
        midnight=scripts.midnight(clock_entity),
    )
    two_days = TibberPricesView(
        span={"end": "day", "offset": scripts.rolling_offset(tomorrow_entity)},
        graph_span="48h",
        midnight=scripts.midnight(clock_entity, tomorrow_entity),
    )
    if day == "rolling_window_autozoom":
        return outlook
    if day != SWITCHABLE:
        return two_days
    views = {
        "outlook": outlook,
        "today": TibberPricesView(span={"start": "day"}),
        "tomorrow": TibberPricesView(
            span={"start": "day", "offset": "+1d"}, skip=scripts.tomorrow_missing(tomorrow_entity), ahead=True
        ),
        "two_days": two_days,
    }
    return replace(
        outlook,
        days=("yesterday", "today", "tomorrow"),
        presets=[view.preset(name, labels[name], ahead_header) for name, view in views.items()],
    )
