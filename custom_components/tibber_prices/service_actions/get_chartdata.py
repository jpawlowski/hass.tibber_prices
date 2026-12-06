"""
Chart data export service handler.

This module implements the `get_chartdata` service, which exports price data in various
formats for chart visualization (ApexCharts, custom dashboards, external integrations).

Features:
- Multiple output formats (array_of_objects, array_of_arrays)
- Custom field naming
- Level/rating filtering
- Period filtering (best_price, peak_price)
- Resolution options (15min intervals, hourly aggregation)
- NULL insertion modes for clean gap visualization
- Currency conversion (major/minor units)
- Custom decimal rounding

Service: tibber_prices.get_chartdata
Response: JSON with chart-ready data

"""

from datetime import datetime, timedelta
import math
import re
import statistics
from typing import TYPE_CHECKING, Any, Final

import probatio

from custom_components.tibber_prices.const import (
    CONF_PRICE_RATING_THRESHOLD_HIGH,
    CONF_PRICE_RATING_THRESHOLD_LOW,
    DEFAULT_PRICE_RATING_THRESHOLD_HIGH,
    DEFAULT_PRICE_RATING_THRESHOLD_LOW,
    DOMAIN,
    PRICE_LEVEL_CHEAP,
    PRICE_LEVEL_EXPENSIVE,
    PRICE_LEVEL_MAPPING,
    PRICE_LEVEL_NORMAL,
    PRICE_LEVEL_VERY_CHEAP,
    PRICE_LEVEL_VERY_EXPENSIVE,
    PRICE_RATING_HIGH,
    PRICE_RATING_LOW,
    PRICE_RATING_MAPPING,
    PRICE_RATING_NORMAL,
    format_price_unit_base,
    format_price_unit_subunit,
    get_currency_info,
    get_currency_name,
)
from custom_components.tibber_prices.coordinator.helpers import get_intervals_for_day_offsets
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from .entity_resolver import or_entity_ref, resolve_entity_references
from .formatters import aggregate_to_hourly, get_period_data, normalize_level_filter, normalize_rating_level_filter
from .helpers import has_tomorrow_data, resolve_service_target

if TYPE_CHECKING:
    from collections.abc import Mapping

    from homeassistant.core import HomeAssistant, ServiceCall


def _is_transition_to_more_expensive(
    current_value: str | None,
    next_value: str | None,
    *,
    use_rating: bool = False,
) -> bool:
    """
    Check if transition from current to next level/rating is to a more expensive segment.

    Args:
        current_value: Current level or rating value
        next_value: Next level or rating value
        use_rating: If True, use rating hierarchy; if False, use level hierarchy

    Returns:
        True if transitioning to a more expensive segment

    """
    hierarchy = PRICE_RATING_MAPPING if use_rating else PRICE_LEVEL_MAPPING

    current_rank = hierarchy.get(current_value, 0) if current_value else 0
    next_rank = hierarchy.get(next_value, 0) if next_value else 0

    return next_rank > current_rank


def _calculate_metadata(
    chart_data: list[dict[str, Any]],
    price_field: str,
    start_time_field: str,
    currency: str,
    *,
    resolution: str,
    subunit_currency: bool = False,
) -> dict[str, Any]:
    """
    Calculate metadata for chart visualization.

    Args:
        chart_data: The chart data array
        price_field: Name of the price field in chart_data
        start_time_field: Name of the start time field
        currency: Currency code (e.g., "EUR", "NOK")
        resolution: Resolution type ("interval" or "hourly")
        subunit_currency: Whether prices are in subunit currency units

    Returns:
        Metadata dictionary with price statistics, yaxis suggestions, and time info

    """
    # Get currency info (returns tuple: base_symbol, subunit_symbol, subunit_name)
    base_symbol, subunit_symbol, subunit_name = get_currency_info(currency)

    # Build currency object with only the active unit
    if subunit_currency:
        currency_obj = {
            "code": currency,
            "symbol": subunit_symbol,
            "name": subunit_name,  # Already capitalized in CURRENCY_INFO
            "unit": format_price_unit_subunit(currency),
        }
    else:
        currency_obj = {
            "code": currency,
            "symbol": base_symbol,
            "name": get_currency_name(currency),  # Full currency name (e.g., "Euro")
            "unit": format_price_unit_base(currency),
        }

    # Extract all prices (excluding None values)
    prices = [item[price_field] for item in chart_data if item.get(price_field) is not None]

    if not prices:
        return {}

    # Parse timestamps to determine day boundaries
    # Group by date (midnight-to-midnight)
    dates_seen = set()
    for item in chart_data:
        timestamp_str = item.get(start_time_field)
        if timestamp_str and item.get(price_field) is not None:
            # Parse ISO timestamp
            dt = datetime.fromisoformat(timestamp_str) if isinstance(timestamp_str, str) else timestamp_str
            date = dt.date()
            dates_seen.add(date)

    # Sort dates to ensure consistent day numbering
    sorted_dates = sorted(dates_seen)

    # Split data by day - dynamically handle any number of days
    days_data: dict[str, list[float]] = {}
    for i, _date in enumerate(sorted_dates, start=1):
        day_key = f"day{i}"
        days_data[day_key] = []

    # Assign prices to their respective days
    for item in chart_data:
        timestamp_str = item.get(start_time_field)
        price = item.get(price_field)
        if timestamp_str and price is not None:
            dt = datetime.fromisoformat(timestamp_str) if isinstance(timestamp_str, str) else timestamp_str
            date = dt.date()
            # Find which day this date corresponds to
            day_index = sorted_dates.index(date) + 1
            day_key = f"day{day_index}"
            days_data[day_key].append(price)

    def calc_stats(data: list[float]) -> dict[str, float]:
        """Calculate comprehensive statistics for a dataset."""
        if not data:
            return {}
        min_val = min(data)
        max_val = max(data)
        mean_val = sum(data) / len(data)
        # CRITICAL: statistics.median() averages the two middle values for
        # even-length data (the common case: a full day is always an even
        # number of 15min/hourly intervals). A naive sorted(data)[len//2]
        # would instead return the upper-middle value, silently overstating
        # the median for every "combined"/per-day stat block.
        median_val = statistics.median(data)

        # Calculate mean_position and median_position (0-1 scale)
        price_range = max_val - min_val
        mean_position = (mean_val - min_val) / price_range if price_range > 0 else 0.5
        median_position = (median_val - min_val) / price_range if price_range > 0 else 0.5

        # Position precision: 2 decimals for subunit currency, 4 for base currency
        position_decimals = 2 if subunit_currency else 4
        # Price precision: 2 decimals for subunit currency, 4 for base currency
        price_decimals = 2 if subunit_currency else 4

        return {
            "min": round(min_val, price_decimals),
            "max": round(max_val, price_decimals),
            "mean": round(mean_val, price_decimals),
            "mean_position": round(mean_position, position_decimals),
            "median": round(median_val, price_decimals),
            "median_position": round(median_position, position_decimals),
        }

    # Calculate stats for combined and per-day data
    combined_stats = calc_stats(prices)

    # Calculate stats for each day dynamically
    per_day_stats: dict[str, dict[str, float]] = {}
    for day_key, day_data in days_data.items():
        if day_data:
            per_day_stats[day_key] = calc_stats(day_data)

    # Calculate suggested yaxis bounds (floor(min) - 1 and ceil(max) + 1)
    yaxis_min = math.floor(combined_stats["min"]) - 1 if combined_stats else 0
    yaxis_max = math.ceil(combined_stats["max"]) + 1 if combined_stats else 100

    # Get time range from chart data
    timestamps = [item[start_time_field] for item in chart_data if item.get(start_time_field)]
    time_range = {}

    if timestamps:
        time_range = {
            "start": timestamps[0],
            "end": timestamps[-1],
            "days_included": list(days_data.keys()),
        }

    # Determine interval duration in minutes based on resolution
    interval_duration_minutes = 15 if resolution == "interval" else 60

    # Calculate suggested yaxis bounds with proportional padding
    # Goal: Same visual "airiness" regardless of price range
    # Strategy: Add padding proportional to data range (min/max spread)
    if combined_stats:
        data_range = combined_stats["max"] - combined_stats["min"]

        # Calculate padding: ~8% of data range below min, ~15% above max
        # These percentages match the visual spacing seen in well-scaled charts
        padding_below = data_range * 0.08
        padding_above = data_range * 0.15

        if subunit_currency:
            # Subunit (ct, øre): round to 1 decimal for cleaner axis labels
            yaxis_min = round(combined_stats["min"] - padding_below, 1)
            yaxis_max = round(combined_stats["max"] + padding_above, 1)
        else:
            # Base currency (€, kr): round to 2 decimals
            yaxis_min = round(combined_stats["min"] - padding_below, 2)
            yaxis_max = round(combined_stats["max"] + padding_above, 2)
    else:
        # Fallback for empty data
        yaxis_min = 0
        yaxis_max = 100 if subunit_currency else 1.0

    return {
        "currency": currency_obj,
        "resolution": interval_duration_minutes,
        "data_count": len(chart_data),
        "price_stats": {"combined": combined_stats, **per_day_stats},
        "yaxis_suggested": {"min": yaxis_min, "max": yaxis_max},
        "time_range": time_range,
    }


# Service constants
CHARTDATA_SERVICE_NAME: Final = "get_chartdata"
ATTR_DAY: Final = "day"
ATTR_ENTRY_ID: Final = "entry_id"
ATTR_VIEW: Final = "view_id"

# Parameter types for entity reference resolution
_CHARTDATA_ENTITY_PARAMS: dict[str, type] = {
    "round_decimals": int,
}

# Service schema
CHARTDATA_SERVICE_SCHEMA: Final = probatio.Schema(
    {
        probatio.Optional(ATTR_ENTRY_ID, default=""): str,
        probatio.Optional("view_id", default=""): str,
        probatio.Optional(ATTR_DAY): probatio.All(
            probatio.Coerce(list), [probatio.In(["yesterday", "today", "tomorrow"])]
        ),
        probatio.Optional("resolution", default="interval"): probatio.In(["interval", "hourly"]),
        probatio.Optional("output_format", default="array_of_objects"): probatio.In(
            ["array_of_objects", "array_of_arrays"]
        ),
        probatio.Optional("array_fields"): str,
        probatio.Optional("subunit_currency", default=False): bool,
        probatio.Optional("round_decimals"): or_entity_ref(
            probatio.All(probatio.Coerce(int), probatio.Range(min=0, max=10))
        ),
        probatio.Optional("include_level", default=False): bool,
        probatio.Optional("include_rating_level", default=False): bool,
        probatio.Optional("include_average", default=False): bool,
        probatio.Optional("price_source", default="total"): probatio.In(["total", "energy", "tax"]),
        probatio.Optional("include_energy", default=False): bool,
        probatio.Optional("include_tax", default=False): bool,
        probatio.Optional("level_filter"): probatio.All(
            probatio.Coerce(list),
            normalize_level_filter,
            [
                probatio.In(
                    [
                        PRICE_LEVEL_VERY_CHEAP,
                        PRICE_LEVEL_CHEAP,
                        PRICE_LEVEL_NORMAL,
                        PRICE_LEVEL_EXPENSIVE,
                        PRICE_LEVEL_VERY_EXPENSIVE,
                    ]
                )
            ],
        ),
        probatio.Optional("rating_level_filter"): probatio.All(
            probatio.Coerce(list),
            normalize_rating_level_filter,
            [probatio.In([PRICE_RATING_LOW, PRICE_RATING_NORMAL, PRICE_RATING_HIGH])],
        ),
        probatio.Optional("insert_nulls", default="none"): probatio.In(["none", "segments", "all"]),
        probatio.Optional("connect_segments", default=False): bool,
        probatio.Optional("add_trailing_null", default=False): bool,
        probatio.Optional("period_filter"): probatio.In(["best_price", "peak_price"]),
        probatio.Optional("start_time_field", default="start_time"): str,
        probatio.Optional("end_time_field", default="end_time"): str,
        probatio.Optional("price_field", default="price_per_kwh"): str,
        probatio.Optional("level_field", default="level"): str,
        probatio.Optional("rating_level_field", default="rating_level"): str,
        probatio.Optional("average_field", default="average"): str,
        probatio.Optional("energy_field", default="energy_price"): str,
        probatio.Optional("tax_field", default="tax"): str,
        probatio.Optional("data_key", default="data"): str,
        probatio.Optional("metadata", default="include"): probatio.In(["include", "only", "none"]),
    }
)


async def handle_chartdata(call: ServiceCall) -> dict[str, Any]:
    """Return price data in chart-friendly format for a get_chartdata call."""
    return build_chartdata_response(call.hass, call.data)


def validate_chartdata_params(params: Mapping[str, Any]) -> dict[str, Any]:
    """
    Validate get_chartdata parameters with the action's own schema.

    Raises:
        probatio.Invalid: If a parameter is unknown or out of range.

    """
    return CHARTDATA_SERVICE_SCHEMA(dict(params))


def build_chartdata_response(hass: HomeAssistant, data: Mapping[str, Any]) -> dict[str, Any]:  # noqa: C901
    """
    Return price data in chart-friendly format.

    This service exports Tibber price data in customizable formats for chart visualization.
    Supports both 15-minute intervals and hourly aggregation, with optional filtering by
    price level, rating level, or period (best_price/peak_price).

    Default behavior (no day parameter):
    - Returns rolling 2-day window for continuous chart display
    - If tomorrow data available: today + tomorrow
    - If tomorrow data NOT available: yesterday + today

    See services.yaml for detailed parameter documentation.

    Args:
        hass: Home Assistant instance.
        data: Parameters already validated by CHARTDATA_SERVICE_SCHEMA.

    Returns:
        Dictionary with chart data in requested format

    Raises:
        ServiceValidationError: If entry_id is missing or invalid, or the parameters
            contradict each other

    """
    # Resolve entity references
    data, resolved_refs = resolve_entity_references(hass, data, _CHARTDATA_ENTITY_PARAMS)

    entry_id: str = data.get(ATTR_ENTRY_ID, "")
    view_device_id: str = data.get(ATTR_VIEW, "")

    # Get coordinator to check data availability
    target = resolve_service_target(hass, entry_id, view_device_id)
    coordinator = target.coordinator

    days_raw = data.get(ATTR_DAY)
    # If no day specified, use rolling 2-day window:
    # - If tomorrow data available: today + tomorrow
    # - If tomorrow data NOT available: yesterday + today
    if days_raw is None:
        days = ["today", "tomorrow"] if has_tomorrow_data(coordinator) else ["yesterday", "today"]
    # Convert single string to list for uniform processing
    elif isinstance(days_raw, str):
        days = [days_raw]
    else:
        days = days_raw

    start_time_field = data.get("start_time_field", "start_time")
    end_time_field = data.get("end_time_field", "end_time")
    price_field = data.get("price_field", "price_per_kwh")
    level_field = data.get("level_field", "level")
    rating_level_field = data.get("rating_level_field", "rating_level")
    average_field = data.get("average_field", "average")
    energy_field = data.get("energy_field", "energy_price")
    tax_field = data.get("tax_field", "tax")
    data_key = data.get("data_key", "data")
    resolution = data.get("resolution", "interval")
    output_format = data.get("output_format", "array_of_objects")
    subunit_currency = data.get("subunit_currency", False)
    metadata = data.get("metadata", "include")
    round_decimals = data.get("round_decimals")
    price_source = data.get("price_source", "total")
    include_level = data.get("include_level", False)
    include_rating_level = data.get("include_rating_level", False)
    include_average = data.get("include_average", False)
    include_energy = data.get("include_energy", False)
    include_tax = data.get("include_tax", False)
    insert_nulls = data.get("insert_nulls", "none")
    connect_segments = data.get("connect_segments", False)
    add_trailing_null = data.get("add_trailing_null", False)
    period_filter = data.get("period_filter")
    # Filter values are already normalized to uppercase by schema validators
    level_filter = data.get("level_filter")
    rating_level_filter = data.get("rating_level_filter")

    # --- Parameter dependency validation ---

    # level_filter and rating_level_filter are mutually exclusive
    if level_filter and rating_level_filter:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="level_and_rating_filter_conflict",
        )

    has_filter = bool(level_filter or rating_level_filter or period_filter)

    # insert_nulls modes "segments"/"all" require a level, rating, or period filter
    if insert_nulls != "none" and not has_filter:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="insert_nulls_requires_filter",
            translation_placeholders={"mode": insert_nulls},
        )

    # insert_nulls="all" is only implemented for level/rating filters, not period_filter
    if insert_nulls == "all" and period_filter and not (level_filter or rating_level_filter):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="insert_nulls_all_with_period_filter",
        )

    # connect_segments requires insert_nulls="segments" (with a filter)
    if connect_segments and insert_nulls != "segments":
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="connect_segments_requires_segments_mode",
        )

    # connect_segments is not applicable to period_filter (periods are already contiguous)
    if connect_segments and period_filter:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="connect_segments_with_period_filter",
        )

    # array_fields is only meaningful with array_of_arrays format
    if data.get("array_fields") and output_format != "array_of_arrays":
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="array_fields_requires_array_format",
        )

    # === METADATA-ONLY MODE ===
    # Early return: calculate and return only metadata, skip all data processing
    if metadata == "only":
        # Get minimal data to calculate metadata (just timestamps and prices)
        # Use helper to get intervals for requested days
        day_offset_map = {"yesterday": -1, "today": 0, "tomorrow": 1}
        offsets = [day_offset_map[day] for day in days]
        all_intervals = get_intervals_for_day_offsets(coordinator.data, offsets)

        # Build minimal chart_data for metadata calculation
        chart_data_for_meta = []
        for interval in all_intervals:
            start_time = interval.get("startsAt")
            price = interval.get(price_source)
            if start_time is not None and price is not None:
                # Convert price to requested currency
                converted_price = round(price * 100, 2) if subunit_currency else round(price, 4)
                chart_data_for_meta.append(
                    {
                        start_time_field: start_time.isoformat() if hasattr(start_time, "isoformat") else start_time,
                        price_field: converted_price,
                    }
                )

        # Calculate metadata
        metadata = _calculate_metadata(
            chart_data=chart_data_for_meta,
            price_field=price_field,
            start_time_field=start_time_field,
            currency=coordinator.data.get("currency", "EUR"),
            resolution=resolution,
            subunit_currency=subunit_currency,
        )

        # Always add yaxis bounds for energy and tax sources so the chart_metadata
        # sensor can expose them regardless of which price_source was requested.
        # This lets get_apexcharts_yaml pick the right axis when price_source != "total".
        def _yaxis_for_source(source: str) -> dict[str, float] | None:
            prices = [
                (round(float(iv[source]) * 100, 2) if subunit_currency else round(float(iv[source]), 4))
                for iv in all_intervals
                if iv.get(source) is not None
            ]
            if not prices:
                return None
            data_range = max(prices) - min(prices)
            padding_below = data_range * 0.08
            padding_above = data_range * 0.15
            if data_range == 0:
                padding_below = abs(prices[0]) * 0.08 or (0.8 if subunit_currency else 0.008)
                padding_above = abs(prices[0]) * 0.15 or (1.5 if subunit_currency else 0.015)
            if subunit_currency:
                return {"min": round(min(prices) - padding_below, 1), "max": round(max(prices) + padding_above, 1)}
            return {"min": round(min(prices) - padding_below, 2), "max": round(max(prices) + padding_above, 2)}

        for extra_source in ("energy", "tax"):
            if extra_source != price_source:
                yaxis_extra = _yaxis_for_source(extra_source)
                if yaxis_extra:
                    metadata[f"yaxis_suggested_{extra_source}"] = yaxis_extra

        result_meta: dict[str, Any] = {"metadata": metadata}
        if resolved_refs:
            result_meta["_resolved"] = resolved_refs
        return result_meta

    # Filter values are already normalized to uppercase by schema validators

    # If array_fields is specified, implicitly enable fields that are used
    array_fields_template = data.get("array_fields")
    if array_fields_template and output_format == "array_of_arrays":
        if level_field in array_fields_template:
            include_level = True
        if rating_level_field in array_fields_template:
            include_rating_level = True
        if average_field in array_fields_template:
            include_average = True
        if energy_field in array_fields_template:
            include_energy = True
        if tax_field in array_fields_template:
            include_tax = True

    # Get thresholds from config for rating aggregation
    threshold_low = coordinator.config_entry.options.get(
        CONF_PRICE_RATING_THRESHOLD_LOW, DEFAULT_PRICE_RATING_THRESHOLD_LOW
    )
    threshold_high = coordinator.config_entry.options.get(
        CONF_PRICE_RATING_THRESHOLD_HIGH, DEFAULT_PRICE_RATING_THRESHOLD_HIGH
    )

    # === SPECIAL HANDLING: Period Filter ===
    # When period_filter is set, return period summaries instead of interval data
    # Period summaries are already complete objects with aggregated data
    if period_filter:
        return get_period_data(
            coordinator=coordinator,
            period_filter=period_filter,
            days=days,
            output_format=output_format,
            subunit_currency=subunit_currency,
            round_decimals=round_decimals,
            level_filter=level_filter,
            rating_level_filter=rating_level_filter,
            include_level=include_level,
            include_rating_level=include_rating_level,
            start_time_field=start_time_field,
            end_time_field=end_time_field,
            price_field=price_field,
            level_field=level_field,
            rating_level_field=rating_level_field,
            data_key=data_key,
            insert_nulls=insert_nulls,
            add_trailing_null=add_trailing_null,
        )

    # === NORMAL HANDLING: Interval Data ===
    # Get price data for all requested days
    chart_data = []

    def _add_energy_tax_fields(data_point: dict, interval: dict, price: float | None) -> None:
        """Add energy and tax fields to a data point if requested and price is not None."""
        if price is None:
            return
        if include_energy and "energy" in interval:
            energy_val = interval["energy"]
            if energy_val is not None:
                energy_val = round(float(energy_val) * 100, 2) if subunit_currency else round(float(energy_val), 4)
                if round_decimals is not None:
                    energy_val = round(energy_val, round_decimals)
                data_point[energy_field] = energy_val
        if include_tax and "tax" in interval:
            tax_val = interval["tax"]
            if tax_val is not None:
                tax_val = round(float(tax_val) * 100, 2) if subunit_currency else round(float(tax_val), 4)
                if round_decimals is not None:
                    tax_val = round(tax_val, round_decimals)
                data_point[tax_field] = tax_val

    # Build set of timestamps that match period_filter if specified
    period_timestamps = None
    if period_filter:
        period_timestamps = set()
        periods_data = coordinator.data.get("pricePeriods", {})
        period_data = periods_data.get(period_filter)
        if period_data:
            period_summaries = period_data.get("periods", [])
            # Period summaries don't contain intervals, only start/end timestamps
            # Build set of all 15-minute intervals within period ranges
            for period_summary in period_summaries:
                start = period_summary.get("start")
                end = period_summary.get("end")
                if start and end:
                    # Generate all 15-minute timestamps within this period
                    current = start
                    while current < end:
                        period_timestamps.add(current.isoformat())
                        current = current + coordinator.time.get_interval_duration()

    # Collect all timestamps if insert_nulls='all' (needed to insert NULLs for missing filter matches)
    all_timestamps = set()
    if insert_nulls == "all" and (level_filter or rating_level_filter):
        # Use helper to get intervals for requested days
        # Map day keys to offsets: yesterday=-1, today=0, tomorrow=1
        day_offset_map = {"yesterday": -1, "today": 0, "tomorrow": 1}
        offsets = [day_offset_map[day] for day in days]
        day_intervals = get_intervals_for_day_offsets(coordinator.data, offsets)
        all_timestamps = _unique_timestamps(day_intervals)

    # Calculate average if requested (per day for average_field)
    # Also build a mapping from date -> day_key for later lookup
    day_averages: dict[str, float] = {}
    date_to_day_key: dict[Any, str] = {}  # Maps date object to "yesterday"/"today"/"tomorrow"

    for day in days:
        # Use helper to get intervals for this day
        # Map day key to offset: yesterday=-1, today=0, tomorrow=1
        day_offset = {"yesterday": -1, "today": 0, "tomorrow": 1}[day]
        day_intervals = get_intervals_for_day_offsets(coordinator.data, [day_offset])

        # Build date -> day_key mapping from actual interval data
        for interval in day_intervals:
            start_time = interval.get("startsAt")
            if start_time and hasattr(start_time, "date"):
                date_to_day_key[start_time.date()] = day

        # Calculate average if requested
        if include_average:
            prices = [p[price_source] for p in day_intervals if p.get(price_source) is not None]
            if prices:
                avg = sum(prices) / len(prices)
                # Apply same transformations as to regular prices
                avg = round(avg * 100, 2) if subunit_currency else round(avg, 4)
                if round_decimals is not None:
                    avg = round(avg, round_decimals)
                day_averages[day] = avg

    # Collect ALL intervals for the selected days as one continuous list
    # This simplifies processing - no special midnight handling needed
    day_offsets = [{"yesterday": -1, "today": 0, "tomorrow": 1}[day] for day in days]
    all_prices = get_intervals_for_day_offsets(coordinator.data, day_offsets)

    # For hourly resolution, aggregate BEFORE processing
    # This keeps the same data format (startsAt, total, level, rating_level)
    # so all subsequent code (filters, insert_nulls, etc.) works unchanged
    if resolution == "hourly":
        all_prices = aggregate_to_hourly(
            all_prices,
            coordinator=coordinator,
            threshold_low=threshold_low,
            threshold_high=threshold_high,
        )
        # Also update all_timestamps for insert_nulls='all' mode
        all_timestamps = _unique_timestamps(all_prices)

    # Helper to get day key from interval timestamp for average lookup
    def _get_day_key_for_interval(interval_start: Any) -> str | None:
        """Determine which day key (yesterday/today/tomorrow) an interval belongs to."""
        if not interval_start or not hasattr(interval_start, "date"):
            return None
        # Use pre-built mapping from actual interval data (TimeService-compatible)
        return date_to_day_key.get(interval_start.date())

    # Process price data - same logic handles both interval and hourly resolution
    # (hourly data was already aggregated above, but has the same format)
    if resolution in ("interval", "hourly"):
        if insert_nulls == "all" and (level_filter or rating_level_filter):
            # Mode 'all': Insert NULL for all timestamps where filter doesn't match
            # Build a map of timestamp -> interval for quick lookup
            # (keyed in UTC: the two 02:00 hours of the DST fall-back are equal as local times)
            interval_map = {
                dt_util.as_utc(interval["startsAt"]): interval for interval in all_prices if interval.get("startsAt")
            }

            # Process all timestamps, filling gaps with NULL
            for start_time in all_timestamps:
                interval = interval_map.get(dt_util.as_utc(start_time))

                if interval is None:
                    # No data for this timestamp - skip entirely
                    continue

                price = interval.get(price_source)
                if price is None:
                    continue

                # Check if this interval matches the filter
                matches_filter = False
                if level_filter and "level" in interval:
                    matches_filter = interval["level"] in level_filter
                elif rating_level_filter and "rating_level" in interval:
                    matches_filter = interval["rating_level"] in rating_level_filter

                # If filter is set but doesn't match, insert NULL price
                if not matches_filter:
                    price = None
                elif price is not None:
                    # Convert to subunit currency (cents/øre) if requested
                    price = round(price * 100, 2) if subunit_currency else round(price, 4)
                    # Apply custom rounding if specified
                    if round_decimals is not None:
                        price = round(price, round_decimals)

                data_point = {
                    start_time_field: start_time.isoformat() if hasattr(start_time, "isoformat") else start_time,
                    price_field: price,
                }

                # Add level if requested (only when price is not NULL)
                if include_level and "level" in interval and price is not None:
                    data_point[level_field] = interval["level"]

                # Add rating_level if requested (only when price is not NULL)
                if include_rating_level and "rating_level" in interval and price is not None:
                    data_point[rating_level_field] = interval["rating_level"]

                # Add average if requested
                day_key = _get_day_key_for_interval(start_time)
                if include_average and day_key and day_key in day_averages:
                    data_point[average_field] = day_averages[day_key]

                # Add energy/tax if requested
                _add_energy_tax_fields(data_point, interval, price)

                chart_data.append(data_point)

        elif insert_nulls == "segments" and period_filter is not None and period_timestamps is not None:
            # Mode 'segments' with period_filter: Insert NULL separators at period boundaries
            # so that separate best/peak price periods appear as distinct areas in the chart,
            # rather than one continuous area spanning the gaps between periods.
            prev_start_time: Any | None = None

            for interval in all_prices:
                start_time = interval.get("startsAt")
                price = interval.get(price_source)

                if start_time is None or price is None:
                    continue

                start_str = start_time.isoformat() if hasattr(start_time, "isoformat") else start_time

                if start_str not in period_timestamps:
                    # Leaving a period — close the previous segment with a NULL
                    if prev_start_time is not None:
                        chart_data.append({start_time_field: start_str, price_field: None})
                        prev_start_time = None
                    continue

                # Still inside a period — check for a temporal gap (new disjoint period starting)
                if prev_start_time is not None:
                    interval_duration = coordinator.time.get_interval_duration()
                    expected = prev_start_time + interval_duration
                    if start_time != expected:
                        prev_str = (
                            prev_start_time.isoformat() if hasattr(prev_start_time, "isoformat") else prev_start_time
                        )
                        chart_data.append({start_time_field: prev_str, price_field: None})

                converted_price = round(price * 100, 2) if subunit_currency else round(price, 4)
                if round_decimals is not None:
                    converted_price = round(converted_price, round_decimals)

                data_point: dict = {
                    start_time_field: start_str,
                    price_field: converted_price,
                }
                if include_level and "level" in interval:
                    data_point[level_field] = interval["level"]
                if include_rating_level and "rating_level" in interval:
                    data_point[rating_level_field] = interval["rating_level"]
                day_key = _get_day_key_for_interval(start_time)
                if include_average and day_key and day_key in day_averages:
                    data_point[average_field] = day_averages[day_key]
                _add_energy_tax_fields(data_point, interval, converted_price)

                chart_data.append(data_point)
                prev_start_time = start_time

        elif insert_nulls == "segments" and (level_filter or rating_level_filter):
            # Mode 'segments': Add NULL points at segment boundaries for clean gaps
            # Process ALL intervals as one continuous list - no special midnight handling needed
            filter_field = "rating_level" if rating_level_filter else "level"
            filter_values = rating_level_filter or level_filter
            use_rating = rating_level_filter is not None

            for i in range(len(all_prices) - 1):
                interval = all_prices[i]
                next_interval = all_prices[i + 1]

                start_time = interval.get("startsAt")
                price = interval.get(price_source)
                next_price = next_interval.get(price_source)
                next_start_time = next_interval.get("startsAt")

                if start_time is None or price is None:
                    continue

                interval_value = interval.get(filter_field)
                next_value = next_interval.get(filter_field)
                prev_value = all_prices[i - 1].get(filter_field) if i > 0 else None
                prev_price = all_prices[i - 1].get(price_source) if i > 0 else None

                # Check if current interval matches filter
                if interval_value in filter_values:  # type: ignore[operator]
                    # Convert price
                    converted_price = round(price * 100, 2) if subunit_currency else round(price, 4)
                    if round_decimals is not None:
                        converted_price = round(converted_price, round_decimals)

                    # Check if this is the START of a new segment (previous interval had different level)
                    # and the transition was from a CHEAPER level (price increase)
                    is_segment_start = prev_value != interval_value and prev_value not in filter_values  # type: ignore[operator]
                    is_from_cheaper = (
                        _is_transition_to_more_expensive(prev_value, interval_value, use_rating=use_rating)
                        if prev_value
                        else False
                    )

                    # Add current point FIRST (tooltip will show here - at the actual price!)
                    data_point = {
                        start_time_field: start_time.isoformat() if hasattr(start_time, "isoformat") else start_time,
                        price_field: converted_price,
                    }

                    if include_level and "level" in interval:
                        data_point[level_field] = interval["level"]
                    if include_rating_level and "rating_level" in interval:
                        data_point[rating_level_field] = interval["rating_level"]

                    day_key = _get_day_key_for_interval(start_time)
                    if include_average and day_key and day_key in day_averages:
                        data_point[average_field] = day_averages[day_key]

                    _add_energy_tax_fields(data_point, interval, converted_price)

                    chart_data.append(data_point)

                    # AFTER the real point: Add END-BRIDGE to draw vertical line DOWN to previous price
                    # This ensures the vertical upward transition line is drawn in THIS (more expensive) color
                    # but the tooltip shows the actual (higher) price
                    if connect_segments and is_segment_start and is_from_cheaper and prev_price is not None:
                        converted_prev_price = round(prev_price * 100, 2) if subunit_currency else round(prev_price, 4)
                        if round_decimals is not None:
                            converted_prev_price = round(converted_prev_price, round_decimals)

                        # End-bridge: draws line DOWN to previous (cheaper) price
                        end_bridge = {
                            start_time_field: start_time.isoformat()
                            if hasattr(start_time, "isoformat")
                            else start_time,
                            price_field: converted_prev_price,  # Go DOWN to previous (cheaper) price
                        }
                        if include_level and "level" in interval:
                            end_bridge[level_field] = interval["level"]  # Keep THIS level for color
                        if include_rating_level and "rating_level" in interval:
                            end_bridge[rating_level_field] = interval["rating_level"]
                        if include_average and day_key and day_key in day_averages:
                            end_bridge[average_field] = day_averages[day_key]
                        chart_data.append(end_bridge)

                        # NULL to stop this "bridge sequence" - prevents line from going to next point
                        null_point = {start_time_field: data_point[start_time_field], price_field: None}
                        chart_data.append(null_point)

                    chart_data.append(data_point)

                    # Check if next interval is different level (segment boundary = END of this segment)
                    if next_value != interval_value:
                        next_start_serialized = (
                            next_start_time.isoformat()
                            if next_start_time and hasattr(next_start_time, "isoformat")
                            else next_start_time
                        )

                        is_to_more_expensive = _is_transition_to_more_expensive(
                            interval_value, next_value, use_rating=use_rating
                        )

                        if connect_segments and next_price is not None:
                            # Connect segments visually at boundaries
                            # Strategy: The vertical line should be drawn by the MORE EXPENSIVE segment
                            #
                            # - Price INCREASE (cheap → expensive): Vertical line belongs to NEXT segment
                            #   → THIS segment just holds at current price, NEXT segment draws the bridge UP
                            #   → We add a hold point here, the start-bridge logic handles the NEXT segment
                            #
                            # - Price DECREASE (expensive → cheap): Vertical line belongs to THIS segment
                            #   → THIS segment draws the bridge DOWN to next price

                            if is_to_more_expensive:
                                # Transition to MORE EXPENSIVE level (price increase)
                                # Just hold at current price - the NEXT segment will draw the upward line
                                # via its start-bridge logic
                                hold_point = {
                                    start_time_field: next_start_serialized,
                                    price_field: converted_price,  # Hold at CURRENT price
                                }
                                if include_level and "level" in interval:
                                    hold_point[level_field] = interval["level"]
                                if include_rating_level and "rating_level" in interval:
                                    hold_point[rating_level_field] = interval["rating_level"]
                                if include_average and day_key and day_key in day_averages:
                                    hold_point[average_field] = day_averages[day_key]
                                chart_data.append(hold_point)
                            else:
                                # Transition to LESS EXPENSIVE or SAME level (price decrease/stable)
                                # Draw the bridge DOWN to the next price in THIS level's color
                                converted_next_price = (
                                    round(next_price * 100, 2) if subunit_currency else round(next_price, 4)
                                )
                                if round_decimals is not None:
                                    converted_next_price = round(converted_next_price, round_decimals)

                                bridge_point = {
                                    start_time_field: next_start_serialized,
                                    price_field: converted_next_price,
                                }
                                if include_level and "level" in interval:
                                    bridge_point[level_field] = interval["level"]
                                if include_rating_level and "rating_level" in interval:
                                    bridge_point[rating_level_field] = interval["rating_level"]
                                if include_average and day_key and day_key in day_averages:
                                    bridge_point[average_field] = day_averages[day_key]
                                chart_data.append(bridge_point)

                            # NULL point: stops the current series
                            null_point = {start_time_field: next_start_serialized, price_field: None}
                            chart_data.append(null_point)
                        else:
                            # Original behavior: Hold current price until next timestamp
                            hold_point = {
                                start_time_field: next_start_serialized,
                                price_field: converted_price,
                            }
                            if include_level and "level" in interval:
                                hold_point[level_field] = interval["level"]
                            if include_rating_level and "rating_level" in interval:
                                hold_point[rating_level_field] = interval["rating_level"]
                            if include_average and day_key and day_key in day_averages:
                                hold_point[average_field] = day_averages[day_key]
                            chart_data.append(hold_point)

                            # Add NULL point to create gap
                            null_point = {start_time_field: next_start_serialized, price_field: None}
                            chart_data.append(null_point)

            # Handle LAST interval of the entire selection (not per-day)
            # The main loop processes up to n-1, so we need to add the last interval
            if all_prices:
                last_interval = all_prices[-1]
                last_start_time = last_interval.get("startsAt")
                last_price = last_interval.get(price_source)
                last_value = last_interval.get(filter_field)

                if last_start_time and last_price is not None and last_value in filter_values:  # type: ignore[operator]
                    # Add the last interval as a data point
                    converted_last_price = round(last_price * 100, 2) if subunit_currency else round(last_price, 4)
                    if round_decimals is not None:
                        converted_last_price = round(converted_last_price, round_decimals)

                    last_data_point = {
                        start_time_field: last_start_time.isoformat()
                        if hasattr(last_start_time, "isoformat")
                        else last_start_time,
                        price_field: converted_last_price,
                    }
                    if include_level and "level" in last_interval:
                        last_data_point[level_field] = last_interval["level"]
                    if include_rating_level and "rating_level" in last_interval:
                        last_data_point[rating_level_field] = last_interval["rating_level"]

                    day_key = _get_day_key_for_interval(last_start_time)
                    if include_average and day_key and day_key in day_averages:
                        last_data_point[average_field] = day_averages[day_key]

                    _add_energy_tax_fields(last_data_point, last_interval, converted_last_price)

                    chart_data.append(last_data_point)

                    # Extend to end of selected time range (midnight after last day)
                    last_dt = last_start_time
                    if last_dt:
                        # Calculate midnight after the last interval
                        next_midnight = last_dt.replace(hour=0, minute=0, second=0, microsecond=0)
                        next_midnight = next_midnight + timedelta(days=1)
                        midnight_timestamp = next_midnight.isoformat()

                        # Add hold point at midnight
                        end_point = {start_time_field: midnight_timestamp, price_field: converted_last_price}
                        if include_level and "level" in last_interval:
                            end_point[level_field] = last_interval["level"]
                        if include_rating_level and "rating_level" in last_interval:
                            end_point[rating_level_field] = last_interval["rating_level"]
                        if include_average and day_key and day_key in day_averages:
                            end_point[average_field] = day_averages[day_key]
                        chart_data.append(end_point)

                        # Add NULL to end series
                        null_point = {start_time_field: midnight_timestamp, price_field: None}
                        chart_data.append(null_point)

        else:
            # Mode 'none' (default): Only return matching intervals, no NULL insertion
            for interval in all_prices:
                start_time = interval.get("startsAt")
                price = interval.get(price_source)

                if start_time is not None and price is not None:
                    # Apply period filter if specified
                    if (
                        period_filter is not None
                        and period_timestamps is not None
                        and start_time not in period_timestamps
                    ):
                        continue

                    # Apply level filter if specified
                    if level_filter is not None and "level" in interval and interval["level"] not in level_filter:
                        continue

                    # Apply rating_level filter if specified
                    if (
                        rating_level_filter is not None
                        and "rating_level" in interval
                        and interval["rating_level"] not in rating_level_filter
                    ):
                        continue

                    # Convert to subunit currency (cents/øre) if requested
                    price = round(price * 100, 2) if subunit_currency else round(price, 4)

                    # Apply custom rounding if specified
                    if round_decimals is not None:
                        price = round(price, round_decimals)

                    data_point = {
                        start_time_field: start_time.isoformat() if hasattr(start_time, "isoformat") else start_time,
                        price_field: price,
                    }

                    # Add level if requested
                    if include_level and "level" in interval:
                        data_point[level_field] = interval["level"]

                    # Add rating_level if requested
                    if include_rating_level and "rating_level" in interval:
                        data_point[rating_level_field] = interval["rating_level"]

                    # Add average if requested
                    day_key = _get_day_key_for_interval(start_time)
                    if include_average and day_key and day_key in day_averages:
                        data_point[average_field] = day_averages[day_key]

                    _add_energy_tax_fields(data_point, interval, price)

                    chart_data.append(data_point)

    # Remove trailing null values ONLY for insert_nulls='segments' mode.
    # For 'all' mode, trailing nulls are intentional (show no-match until end of day).
    # For 'segments' mode, trailing nulls cause ApexCharts header to show "N/A".
    # Internal nulls at segment boundaries are preserved for gap visualization.
    if insert_nulls == "segments":
        while chart_data and chart_data[-1].get(price_field) is None:
            chart_data.pop()

    # Convert to array of arrays format if requested
    if output_format == "array_of_arrays":
        array_fields_template = data.get("array_fields")

        # Default: nur timestamp und price
        if not array_fields_template:
            array_fields_template = f"{{{start_time_field}}}, {{{price_field}}}"

        # Parse template to extract field names
        field_pattern = re.compile(r"\{([^}]+)\}")
        field_names = field_pattern.findall(array_fields_template)

        if not field_names:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_array_fields",
                translation_placeholders={"template": array_fields_template},
            )

        # Convert to [[field1, field2, ...], ...] format
        points = []
        for item in chart_data:
            row = []
            for field_name in field_names:
                # Get value from item, or None if field doesn't exist
                value = item.get(field_name)
                row.append(value)
            points.append(row)

        # Add final null point for stepline rendering if requested
        # (some chart libraries need this to prevent extrapolation to viewport edge)
        if add_trailing_null and points:
            null_row = [points[-1][0]] + [None] * (len(field_names) - 1)
            points.append(null_row)

        # Calculate metadata (before adding trailing null to chart_data)
        result = {data_key: points}
        if metadata in ("include", "only"):
            metadata_obj = _calculate_metadata(
                chart_data=chart_data,
                price_field=price_field,
                start_time_field=start_time_field,
                currency=coordinator.data.get("currency", "EUR"),
                resolution=resolution,
                subunit_currency=subunit_currency,
            )
            if metadata_obj:
                result["metadata"] = metadata_obj  # type: ignore[index]
        if resolved_refs:
            result["_resolved"] = resolved_refs  # type: ignore[index]
        return result

    # Calculate metadata (before adding trailing null)
    result = {data_key: chart_data}
    if metadata in ("include", "only"):
        metadata_obj = _calculate_metadata(
            chart_data=chart_data,
            price_field=price_field,
            start_time_field=start_time_field,
            currency=coordinator.data.get("currency", "EUR"),
            resolution=resolution,
            subunit_currency=subunit_currency,
        )
        if metadata_obj:
            result["metadata"] = metadata_obj  # type: ignore[index]

    # Add trailing null point for array_of_objects format if requested
    if add_trailing_null and chart_data:
        # Create a null point with only timestamp from last item, all other fields as None
        last_item = chart_data[-1]
        null_point = {start_time_field: last_item.get(start_time_field)}
        # Set all other potential fields to None
        for field in [price_field, level_field, rating_level_field, average_field]:
            if field in last_item:
                null_point[field] = None
        chart_data.append(null_point)

    if resolved_refs:
        result["_resolved"] = resolved_refs  # type: ignore[index]

    return result


def _unique_timestamps(intervals: list[dict]) -> list[datetime]:
    """
    Return the distinct interval starts in time order.

    Deduplicated and sorted in UTC: local datetimes in one zone compare without their
    DST fold, so a set would merge the two 02:00 hours of the fall-back day.
    """
    starts = {
        dt_util.as_utc(interval["startsAt"]): interval["startsAt"] for interval in intervals if interval.get("startsAt")
    }
    return [starts[key] for key in sorted(starts)]
