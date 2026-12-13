"""The ApexCharts card, assembled from its series, views and scripts."""

from typing import TYPE_CHECKING, Any, Final

from custom_components.tibber_prices.const import (
    CHEAP_PRICE_LEVELS,
    DOMAIN,
    EXPENSIVE_PRICE_LEVELS,
    PRICE_LEVEL_NORMAL,
    PRICE_RATING_HIGH,
    PRICE_RATING_LOW,
    PRICE_RATING_NORMAL,
    get_display_unit_factor,
    get_display_unit_string,
)
from custom_components.tibber_prices.service_actions.helpers import resolve_service_target
from custom_components.tibber_prices.utils.chart_formatters import get_level_translation
from custom_components.tibber_prices.utils.translations import async_load_translations, get_translation
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_registry import async_entries_for_config_entry, async_get as async_get_entity_registry

from . import scripts
from .generator import TibberPricesChartSource
from .notifications import async_notify_issues
from .series import BEST_PRICE_ID, LEVEL_COLORS, PEAK_PRICE_ID, TibberPricesLevelSeries, TibberPricesSeriesPlan
from .views import SWITCHABLE, build_view

if TYPE_CHECKING:
    from collections.abc import Mapping

    from custom_components.tibber_prices.service_actions.helpers import ServiceTarget
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_registry import EntityRegistry, RegistryEntry

# The sensors that stand for each level (a tap on the level opens it), by the day the chart shows
_LEVEL_SENSORS: Final = {
    "rating_level": {
        "lowest_price": (PRICE_RATING_LOW,),
        "average_price": (PRICE_RATING_NORMAL,),
        "highest_price": (PRICE_RATING_HIGH,),
    },
    "level": {
        "lowest_price": CHEAP_PRICE_LEVELS,
        "average_price": (PRICE_LEVEL_NORMAL,),
        "highest_price": EXPENSIVE_PRICE_LEVELS,
    },
}

# Area fill: strong at the price, fading towards the axis
_FILL: Final = {
    "type": "gradient",
    "gradient": {
        "shade": "light",
        "type": "vertical",
        "shadeIntensity": 0.2,
        "opacityFrom": 0.7,
        "opacityTo": 0.25,
        "stops": [50, 100],
    },
}


class _HomeEntities:
    """The home's (or view's) sensors the card refers to, found by the key in their unique ID."""

    def __init__(self, registry: EntityRegistry, entry_id: str, subentry_id: str | None) -> None:
        # The unique ID is `<entry>_<key>`, or `<entry>_<subentry>_<key>` for a view's entities
        prefix = f"{entry_id}_{subentry_id}_" if subentry_id else f"{entry_id}_"
        self._entries: dict[str, RegistryEntry] = {
            entity.unique_id.removeprefix(prefix): entity
            for entity in async_entries_for_config_entry(registry, entry_id)
            if entity.config_subentry_id == subentry_id and entity.unique_id.startswith(prefix)
        }

    def entry(self, key: str) -> RegistryEntry | None:
        return self._entries.get(key)

    def entity_id(self, key: str) -> str | None:
        """The entity ID of an enabled entity; a disabled one has no state for the card to read."""
        entity = self._entries.get(key)
        return entity.entity_id if entity and entity.disabled_by is None else None

    def any_sensor(self) -> str | None:
        return next(
            (e.entity_id for e in self._entries.values() if e.domain == "sensor" and e.disabled_by is None), None
        )


async def async_build_apexcharts_card(
    hass: HomeAssistant,
    data: Mapping[str, Any],
    *,
    notify: bool = True,
    target: ServiceTarget | None = None,
    title: bool = True,
) -> dict[str, Any]:
    """
    Build the ApexCharts card for already validated service data.

    Shared by get_apexcharts_yaml and get_dashboard_yaml, which places one card per chart tab.
    `notify=False` skips this action's own notifications (a disabled Chart Metadata sensor,
    a missing card): get_dashboard_yaml builds many charts and reports what's missing once, in
    its own notification. `target` is the home already resolved from the data (one lookup for
    all of get_dashboard_yaml's charts). `title=False` leaves the title out, for a chart in a
    tab that already names it.
    """
    day: str | None = data.get("day")
    level_type: str = data.get("level_type", "rating_level")
    resolution: str = data.get("resolution", "interval")
    price_source: str = data.get("price_source", "total")
    if day == SWITCHABLE and resolution == SWITCHABLE:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="apexcharts_two_switches")

    # Labels in the requested language, else the system language (not the viewer's profile language)
    language = data.get("language") or hass.config.language or "en"
    await async_load_translations(hass, language)

    view_id: str = data.get("view_id", "")
    if target is None:
        target = resolve_service_target(hass, data.get("entry_id", ""), view_id)
    # A generated card references its data by entity ID; a headless view has no entities to reference
    if target.coordinator.headless:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="headless_view_has_no_entities")
    entry = target.entry
    home = _HomeEntities(
        async_get_entity_registry(hass), entry.entry_id, target.subentry.subentry_id if target.subentry else None
    )

    clock_entity = home.entity_id("current_interval_price")
    day_suffix = "tomorrow" if day == "tomorrow" else "today"
    level_entities = {
        level: entity_id
        for sensor, levels in _LEVEL_SENSORS[level_type].items()
        if (entity_id := home.entity_id(f"{sensor}_{day_suffix}"))
        for level in levels
    }
    anchor = clock_entity or next(iter(level_entities.values()), None) or home.any_sensor() or ""

    def label(*path: str) -> str:
        return get_translation(list(path), language) or path[-1]

    # The sensor's state is the total price; a chart of now draws its own current price
    ahead_header = "raw" if clock_entity and price_source == "total" else "before_now"
    view = build_view(
        day,
        tomorrow_entity=home.entity_id("tomorrow_data_available"),
        clock_entity=clock_entity or anchor,
        labels={key: label("dashboard", key) for key in ("outlook", "today", "tomorrow", "two_days")},
        ahead_header=ahead_header,
    )
    use_subunit = get_display_unit_factor(entry) == 100
    highlight_best = data.get("highlight_best_price", True)
    highlight_peak = data.get("highlight_peak_price", False)
    overlays = [
        (overlay_id, f"{symbol} {label('apexcharts', f'{overlay_id}_period_name')}")
        for overlay_id, symbol, wanted in ((BEST_PRICE_ID, "▼", highlight_best), (PEAK_PRICE_ID, "▲", highlight_peak))
        if wanted and level_entities
    ]
    plan = TibberPricesSeriesPlan(
        source=TibberPricesChartSource(
            entry_id=entry.entry_id,
            view_id=view_id,
            days=view.days,
            price_source=price_source,
            subunit=use_subunit,
        ),
        level_filter="rating_level_filter" if level_type == "rating_level" else "level_filter",
        levels=tuple(
            TibberPricesLevelSeries(level, get_level_translation(level, level_type, language), color, entity_id)
            for level, color in LEVEL_COLORS[level_type]
            if (entity_id := level_entities.get(level))
        ),
        price_entity=anchor,
        price_name=label("apexcharts", "price_name"),
        price_in_header=ahead_header if view.ahead else "before_now",
        overlays=tuple(overlays),
    )

    chart_title = label("apexcharts", "title_rating_level" if level_type == "rating_level" else "title_level")
    if day in ("yesterday", "today", "tomorrow"):
        chart_title = f"{chart_title} - {label('selector', 'day', 'options', day)}"

    price_unit = get_display_unit_string(entry, target.coordinator.data.get("currency", "EUR"))
    metadata = home.entry("chart_metadata")
    metadata_entity = metadata.entity_id if metadata and view.scaled_by_metadata else None
    price_axis: dict[str, Any] = {"id": "price"}
    price_apex: dict[str, Any] = {"decimalsInFloat": 0 if use_subunit else 1}
    if metadata_entity:
        suffix = "" if price_source == "total" else f"_{price_source}"
        price_axis |= {
            "min": scripts.metadata_bound(metadata_entity, f"yaxis_min{suffix}"),
            "max": scripts.metadata_bound(metadata_entity, f"yaxis_max{suffix}"),
        }
        price_apex |= {"forceNiceScale": True, "tickAmount": 4}

    def resolution_config(chart_resolution: str) -> dict[str, Any]:
        """The parts of the card that depend on the resolution: title, price axis, series."""
        hourly = chart_resolution == "hourly"
        unit = f"{price_unit} (Ø)" if hourly else price_unit
        config: dict[str, Any] = {
            "yaxis": [
                {**price_axis, "apex_config": {**price_apex, "title": {"text": unit}}},
                {"id": "highlight", "min": 0, "max": 1, "show": False},
            ],
            "series": plan.build(chart_resolution),
        }
        if title:
            config["header"] = {
                "title": f"{chart_title} {label('apexcharts', 'hourly_suffix')}" if hourly else chart_title
            }
        return config

    base = resolution_config("interval" if resolution == SWITCHABLE else resolution)
    card: dict[str, Any] = {
        "type": "custom:apexcharts-card",
        "header": base.get("header", {}),
        "graph_span": view.graph_span,
        "span": view.span,
        "now": {"show": True, "color": "#8e24aa"},
        "all_series_config": {"float_precision": 2},
        "apex_config": {
            "chart": {"animations": {"enabled": False}},
            "stroke": {"curve": "stepline"},
            "fill": _FILL,
            "dataLabels": {"enabled": False},
            "legend": {"show": plan.has_legend},
            "annotations": view.annotations,
        },
        "modern_tooltip": {
            "custom": scripts.tooltip(
                plan.price_index,
                [(plan.price_index + 1 + i, level) for i, level in enumerate(plan.levels)],
                [(i, name) for i, (_, name) in enumerate(overlays)],
            )
        },
        "yaxis": base["yaxis"],
        "series": base["series"],
    }
    if view.presets:
        card["range_selector"] = {"presets": view.presets}
    elif resolution == SWITCHABLE:
        hourly = resolution_config("hourly")
        hourly["series"] = [{"id": s["id"], "data_generator": s["data_generator"]} for s in hourly["series"]]
        card["range_selector"] = {
            "presets": [
                {"name": "15min", "label": label("dashboard", "resolution_15min")},
                {"name": "60min", "label": label("dashboard", "resolution_hourly"), "config": hourly},
            ]
        }

    if notify:
        metadata_disabled = view.scaled_by_metadata and (metadata is None or metadata.disabled_by is not None)
        await async_notify_issues(hass, entry.entry_id, language, metadata_disabled=metadata_disabled)
    return card
