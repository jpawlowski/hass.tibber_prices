"""Period overlap resolution logic."""

import logging
from typing import TYPE_CHECKING, Any

from custom_components.tibber_prices.utils.price import (
    aggregate_period_levels,
    aggregate_period_ratings,
    calculate_coefficient_of_variation,
    calculate_volatility_level,
)
from homeassistant.util import dt as dt_util

from .period_building import calculate_reference_prices, split_intervals_by_day
from .period_statistics import (
    build_period_summary_dict,
    calculate_aggregated_rating_difference,
    calculate_period_price_diff,
    calculate_period_price_statistics,
)
from .types import (
    LOW_PRICE_QUALITY_BYPASS_THRESHOLD,
    PERIOD_MAX_CV,
    RELAXED_EXTENSION_REACH,
    TibberPricesPeriodData,
    TibberPricesPeriodStatistics,
    TibberPricesThresholdConfig,
)

if TYPE_CHECKING:
    from datetime import datetime

    from custom_components.tibber_prices.coordinator.time_service import TibberPricesTimeService

    from .types import TibberPricesPeriodConfig

_LOGGER = logging.getLogger(__name__)
_LOGGER_DETAILS = logging.getLogger(__name__ + ".details")

# Module-local log indentation (each module starts at level 0)
INDENT_L0 = ""  # Entry point / main function
INDENT_L1 = "  "  # Nested logic / loop iterations
INDENT_L2 = "    "  # Deeper nesting


def _estimate_merged_cv(period1: dict, period2: dict) -> float | None:
    """
    Estimate the CV of a merged period from two period summaries.

    Since we don't have the raw prices, we estimate using the combined min/max range.
    This is a conservative estimate - the actual CV could be higher or lower.

    Formula: CV ≈ (range / 2) / mean * 100
    Where range = max - min, mean = (min + max) / 2

    This approximation assumes roughly uniform distribution within the range.
    """
    p1_min = period1.get("price_min")
    p1_max = period1.get("price_max")
    p2_min = period2.get("price_min")
    p2_max = period2.get("price_max")

    if p1_min is None or p1_max is None or p2_min is None or p2_max is None:
        return None

    combined_min = min(float(p1_min), float(p2_min))
    combined_max = max(float(p1_max), float(p2_max))

    if combined_min <= 0:
        return None

    combined_mean = (combined_min + combined_max) / 2
    price_range = combined_max - combined_min

    # CV estimate based on range (assuming uniform distribution)
    # For uniform distribution: std_dev ≈ range / sqrt(12) ≈ range / 3.46
    return (price_range / 3.46) / combined_mean * 100


RELAXATION_ATTRIBUTES = (
    "relaxation_active",
    "relaxation_level",
    "relaxation_threshold_original_percent",
    "relaxation_threshold_applied_percent",
    "duration_fallback_active",
    "duration_fallback_min_length",
)
INTERVAL_COUNT_ATTRIBUTES = (
    "period_interval_level_gap_count",
    "period_interval_flex_gap_count",
    "period_interval_smoothed_count",
)


def _apply_relaxation_of_larger_part(merged: dict, period1: dict, period2: dict) -> None:
    """Give the merged period the relaxation attributes of the part with more intervals (period1 on a tie)."""
    larger = (
        period2
        if (period2.get("period_interval_count") or 0) > (period1.get("period_interval_count") or 0)
        else period1
    )
    for attr in RELAXATION_ATTRIBUTES:
        if attr in larger:
            merged[attr] = larger[attr]
        else:
            merged.pop(attr, None)


def _sum_interval_counts(
    merged: dict, period1: dict, period2: dict, attributes: tuple[str, ...] = INTERVAL_COUNT_ATTRIBUTES
) -> None:
    """Add up the per-interval counters both parts carry."""
    for attr in attributes:
        values = [int(value) for period in (period1, period2) if (value := period.get(attr)) is not None]
        if values:
            merged[attr] = sum(values)


def recalculate_period_metadata(periods: list[dict], *, time: TibberPricesTimeService) -> None:
    """
    Recalculate period metadata after merging periods.

    Updates period_position, period_count_total, and period_count_remaining for all periods
    based on chronological order.

    This must be called after resolve_period_overlaps() to ensure metadata
    reflects the final merged period list.

    Args:
        periods: List of period summary dicts (mutated in-place)
        time: TibberPricesTimeService instance (required)

    """
    if not periods:
        return

    # Sort periods chronologically by start time
    periods.sort(key=lambda p: dt_util.as_utc(p.get("start") or time.now()))

    # Update metadata for all periods
    total_periods = len(periods)

    for position, period in enumerate(periods, 1):
        period["period_position"] = position
        period["period_count_total"] = total_periods
        period["period_count_remaining"] = total_periods - position


def _merge_adjacent_periods_from_summaries(period1: dict, period2: dict) -> dict:
    """
    Merge two adjacent or overlapping periods from summary data only.

    Takes the earliest start time and latest end time. The relaxation attributes come from
    the part with more intervals (see `_apply_relaxation_of_larger_part()`), and the gap and
    smoothing counters of both parts are added up.

    Price statistics are recombined from both periods so the merged period
    reflects the actual span (rather than only period1's stats):
    - price_min: min(period1.price_min, period2.price_min)
    - price_max: max(period1.price_max, period2.price_max)
    - price_spread: max - min (recomputed)
    - price_mean: weighted by period_interval_count when available, else
      weighted by duration_minutes (kept simple - exact mean would require
      raw interval prices that aren't carried in the period dict).

    Note: price_median and price_coefficient_variation_percent are intentionally NOT
    recomputed because they cannot be derived from summary stats. They retain
    period1's values; downstream consumers must treat them as approximate for
    merged periods (the `merged_from` marker indicates this).

    """
    # Take earliest start and latest end
    merged_start = min(period1["start"], period2["start"], key=dt_util.as_utc)
    merged_end = max(period1["end"], period2["end"], key=dt_util.as_utc)
    merged_duration = int((dt_util.as_utc(merged_end) - dt_util.as_utc(merged_start)).total_seconds() / 60)

    # Start with period1 as base (keeps period_position, period_count_*, ratings, etc.)
    merged = period1.copy()

    # Update time boundaries
    merged["start"] = merged_start
    merged["end"] = merged_end
    merged["duration_minutes"] = merged_duration

    # Recombine price extremes from both periods
    p1_min = period1.get("price_min")
    p2_min = period2.get("price_min")
    p1_max = period1.get("price_max")
    p2_max = period2.get("price_max")

    if p1_min is not None and p2_min is not None:
        merged["price_min"] = round(min(float(p1_min), float(p2_min)), 4)
    if p1_max is not None and p2_max is not None:
        merged["price_max"] = round(max(float(p1_max), float(p2_max)), 4)
    if merged.get("price_min") is not None and merged.get("price_max") is not None:
        merged["price_spread"] = round(float(merged["price_max"]) - float(merged["price_min"]), 4)

    # Weighted mean: prefer interval count, fall back to duration
    p1_mean = period1.get("price_mean")
    p2_mean = period2.get("price_mean")
    if p1_mean is not None and p2_mean is not None:
        p1_weight = period1.get("period_interval_count") or period1.get("duration_minutes") or 1
        p2_weight = period2.get("period_interval_count") or period2.get("duration_minutes") or 1
        total_weight = p1_weight + p2_weight
        if total_weight > 0:
            merged["price_mean"] = round(
                (float(p1_mean) * p1_weight + float(p2_mean) * p2_weight) / total_weight,
                4,
            )

    # Combine interval count if both have it (overlaps will overcount slightly,
    # which is acceptable for the weighted-mean use case above)
    p1_iv = period1.get("period_interval_count")
    p2_iv = period2.get("period_interval_count")
    if p1_iv is not None and p2_iv is not None:
        merged["period_interval_count"] = int(p1_iv) + int(p2_iv)

    _apply_relaxation_of_larger_part(merged, period1, period2)
    _sum_interval_counts(merged, period1, period2)

    # Mark as merged (for debugging) - downstream consumers can detect that
    # price_median / price_coefficient_variation_percent are approximate.
    merged["merged_from"] = {
        "period1_start": period1["start"].isoformat(),
        "period1_end": period1["end"].isoformat(),
        "period2_start": period2["start"].isoformat(),
        "period2_end": period2["end"].isoformat(),
    }

    _LOGGER_DETAILS.debug(
        "%sMerged periods: %s-%s + %s-%s → %s-%s (duration: %d min, mean: %s)",
        INDENT_L2,
        period1["start"].strftime("%H:%M"),
        period1["end"].strftime("%H:%M"),
        period2["start"].strftime("%H:%M"),
        period2["end"].strftime("%H:%M"),
        merged_start.strftime("%H:%M"),
        merged_end.strftime("%H:%M"),
        merged_duration,
        merged.get("price_mean"),
    )

    return merged


def _build_raw_merge_context(
    all_prices: list[dict],
    config: TibberPricesPeriodConfig,
    *,
    time: TibberPricesTimeService,
) -> dict[str, Any] | None:
    """Build reusable context for raw-interval merge recomputation."""
    sorted_prices = sorted(
        all_prices,
        key=lambda price_data: dt_util.as_utc(time.get_interval_time(price_data) or time.now()),
    )

    interval_lookup: dict[datetime, dict] = {}
    for price_data in sorted_prices:
        if (interval_start := time.get_interval_time(price_data)) is not None:
            interval_lookup[dt_util.as_utc(interval_start)] = price_data

    if not interval_lookup:
        return None

    intervals_by_day, avg_price_by_day = split_intervals_by_day(sorted_prices, time=time)
    ref_prices = calculate_reference_prices(intervals_by_day, reverse_sort=config.reverse_sort)
    thresholds = TibberPricesThresholdConfig(
        threshold_low=config.threshold_low,
        threshold_high=config.threshold_high,
        threshold_volatility_moderate=config.threshold_volatility_moderate,
        threshold_volatility_high=config.threshold_volatility_high,
        threshold_volatility_very_high=config.threshold_volatility_very_high,
        reverse_sort=config.reverse_sort,
    )

    return {
        "interval_duration": time.get_interval_duration(),
        "interval_lookup": interval_lookup,
        "time": time,
        "price_context": {
            "ref_prices": ref_prices,
            "avg_prices": avg_price_by_day,
            "intervals_by_day": intervals_by_day,
        },
        "thresholds": thresholds,
    }


def _collect_period_price_data(
    merged_start: Any,
    merged_end: Any,
    merge_context: dict[str, Any],
) -> list[dict] | None:
    """Collect the contiguous raw intervals for a merged period span, stepping in UTC."""
    interval_lookup = merge_context["interval_lookup"]
    interval_duration = merge_context["interval_duration"]

    period_price_data: list[dict] = []
    cursor = dt_util.as_utc(merged_start)
    end = dt_util.as_utc(merged_end)

    while cursor < end:
        if (price_data := interval_lookup.get(cursor)) is None:
            return None
        period_price_data.append(price_data)
        cursor += interval_duration

    return period_price_data


def _rebuild_merged_period_from_raw(
    period1: dict,
    period2: dict,
    merge_context: dict[str, Any],
) -> dict | None:
    """Rebuild merged period statistics from the raw interval union."""
    merged_start = min(period1["start"], period2["start"], key=dt_util.as_utc)
    merged_end = max(period1["end"], period2["end"], key=dt_util.as_utc)
    period_price_data = _collect_period_price_data(merged_start, merged_end, merge_context)

    if not period_price_data:
        return None

    thresholds = merge_context["thresholds"]
    price_context = merge_context["price_context"]

    aggregated_level = aggregate_period_levels(period_price_data)
    aggregated_rating = None
    if thresholds.threshold_low is not None and thresholds.threshold_high is not None:
        aggregated_rating, _ = aggregate_period_ratings(
            period_price_data,
            thresholds.threshold_low,
            thresholds.threshold_high,
        )

    price_stats = calculate_period_price_statistics(period_price_data)
    period_price_diff, period_price_diff_pct = calculate_period_price_diff(
        price_stats["price_mean"],
        merged_start,
        price_context,
    )
    prices_for_volatility = [float(price_data["total"]) for price_data in period_price_data if "total" in price_data]
    period_cv = calculate_coefficient_of_variation(prices_for_volatility)
    volatility = calculate_volatility_level(
        prices_for_volatility,
        threshold_moderate=thresholds.threshold_volatility_moderate,
        threshold_high=thresholds.threshold_volatility_high,
        threshold_very_high=thresholds.threshold_volatility_very_high,
    ).lower()
    rating_difference_pct = calculate_aggregated_rating_difference(period_price_data)

    merged = build_period_summary_dict(
        TibberPricesPeriodData(
            start_time=merged_start,
            end_time=merged_end,
            period_length=len(period_price_data),
            period_idx=1,
            total_periods=1,
        ),
        TibberPricesPeriodStatistics(
            aggregated_level=aggregated_level,
            aggregated_rating=aggregated_rating,
            rating_difference_pct=rating_difference_pct,
            price_mean=price_stats["price_mean"],
            price_median=price_stats["price_median"],
            price_min=price_stats["price_min"],
            price_max=price_stats["price_max"],
            price_spread=price_stats["price_spread"],
            volatility=volatility,
            coefficient_of_variation=round(period_cv, 1) if period_cv is not None else None,
            period_price_diff=period_price_diff,
            period_price_diff_pct=period_price_diff_pct,
        ),
        reverse_sort=thresholds.reverse_sort,
        price_context=price_context,
    )

    for attr in ("geometric_extension_active", "geometric_extension_attempted", "segment_forced"):
        if period1.get(attr) or period2.get(attr):
            merged[attr] = True

    _apply_relaxation_of_larger_part(merged, period1, period2)
    _sum_interval_counts(
        merged,
        period1,
        period2,
        (*INTERVAL_COUNT_ATTRIBUTES, "geometric_extension_intervals", "extension_intervals_added"),
    )

    merged["merged_from"] = {
        "period1_start": period1["start"].isoformat(),
        "period1_end": period1["end"].isoformat(),
        "period2_start": period2["start"].isoformat(),
        "period2_end": period2["end"].isoformat(),
    }

    _LOGGER_DETAILS.debug(
        "%sMerged periods from raw intervals: %s-%s + %s-%s → %s-%s (intervals: %d, mean: %s)",
        INDENT_L2,
        period1["start"].strftime("%H:%M"),
        period1["end"].strftime("%H:%M"),
        period2["start"].strftime("%H:%M"),
        period2["end"].strftime("%H:%M"),
        merged_start.strftime("%H:%M"),
        merged_end.strftime("%H:%M"),
        merged.get("period_interval_count"),
        merged.get("price_mean"),
    )

    return merged


def merge_adjacent_periods(
    period1: dict,
    period2: dict,
    *,
    merge_context: dict[str, Any] | None = None,
) -> dict:
    """
    Merge two adjacent or overlapping periods into one.

    When raw interval data is available, rebuild the merged summary from the
    underlying interval union so medians, CV, ratings, and interval counts stay
    exact after overlap resolution. Falls back to the previous summary-based
    approximation if the raw slice cannot be recovered.

    """
    if merge_context is not None and (recomputed := _rebuild_merged_period_from_raw(period1, period2, merge_context)):
        return recomputed

    if merge_context is not None:
        _LOGGER.debug(
            "Falling back to summary-based merge for %s-%s + %s-%s",
            period1["start"].strftime("%H:%M"),
            period1["end"].strftime("%H:%M"),
            period2["start"].strftime("%H:%M"),
            period2["end"].strftime("%H:%M"),
        )

    return _merge_adjacent_periods_from_summaries(period1, period2)


def check_merge_quality_gate(periods_to_merge: list[dict], relaxed: dict) -> bool:
    """
    Check if merging would create a period that's too heterogeneous.

    Returns True if merge is allowed, False if blocked by Quality Gate.
    """
    relaxed_start = relaxed["start"]
    relaxed_end = relaxed["end"]

    for existing in periods_to_merge:
        # Low absolute price bypass: if the combined price level is very cheap,
        # the quality gate is bypassed (same logic as in _check_period_quality).
        # Estimated combined mean = (combined_min + combined_max) / 2
        r_min = relaxed.get("price_min")
        r_max = relaxed.get("price_max")
        e_min = existing.get("price_min")
        e_max = existing.get("price_max")
        if r_min is not None and r_max is not None and e_min is not None and e_max is not None:
            combined_min = min(float(r_min), float(e_min))
            combined_max = max(float(r_max), float(e_max))
            combined_mean = (combined_min + combined_max) / 2
            if combined_mean < LOW_PRICE_QUALITY_BYPASS_THRESHOLD:
                continue  # Very low absolute price → allow merge, check next pair

        estimated_cv = _estimate_merged_cv(existing, relaxed)
        if estimated_cv is not None and estimated_cv > PERIOD_MAX_CV:
            _LOGGER.debug(
                "Merge blocked by Quality Gate: %s-%s + %s-%s would have CV≈%.1f%% (max: %.1f%%)",
                existing["start"].strftime("%H:%M"),
                existing["end"].strftime("%H:%M"),
                relaxed_start.strftime("%H:%M"),
                relaxed_end.strftime("%H:%M"),
                estimated_cv,
                PERIOD_MAX_CV,
            )
            return False
    return True


def _is_close_to_mean(start: datetime, mean: float, merge_context: dict[str, Any]) -> bool:
    """Return True when the interval lies at most `RELAXED_EXTENSION_REACH` of flex beyond the period mean.

    The reach is measured like flex, on the interval's own day: as a share of the gap between that
    day's mean and its reference price. `start` is in UTC.
    """
    if (price_data := merge_context["interval_lookup"].get(start)) is None:
        return False
    price_context = merge_context["price_context"]
    day = merge_context["time"].get_interval_time(price_data).date()
    if day not in price_context["avg_prices"] or day not in price_context["ref_prices"]:
        return False
    reach = RELAXED_EXTENSION_REACH * abs(price_context["avg_prices"][day] - price_context["ref_prices"][day])
    price = float(price_data["total"])
    return price >= mean - reach if merge_context["thresholds"].reverse_sort else price <= mean + reach


def _extend_toward_candidate(
    period: dict,
    relaxed: dict,
    merge_context: dict[str, Any],
    *,
    left_limit: datetime | None,
    right_limit: datetime | None,
) -> dict:
    """
    Grow a period into the relaxed candidate that overlaps or touches it, by close-in-price intervals only.

    Walks outward from each edge while the next interval lies inside the candidate, at least one
    interval away from the neighbouring period, and close to the period's mean
    (`_is_close_to_mean()`). The rest of the candidate is dropped, however its overlap with the
    period is cut.
    """
    period_price_data = _collect_period_price_data(period["start"], period["end"], merge_context)
    if not period_price_data:
        return period
    mean = sum(float(price_data["total"]) for price_data in period_price_data) / len(period_price_data)
    duration = merge_context["interval_duration"]
    utc = dt_util.as_utc
    lower = utc(relaxed["start"]) if left_limit is None else max(utc(relaxed["start"]), utc(left_limit) + duration)
    upper = utc(relaxed["end"]) if right_limit is None else min(utc(relaxed["end"]), utc(right_limit) - duration)

    period_start, period_end = utc(period["start"]), utc(period["end"])
    start, end = period_start, period_end
    while start - duration >= lower and _is_close_to_mean(start - duration, mean, merge_context):
        start -= duration
    while end + duration <= upper and _is_close_to_mean(end, mean, merge_context):
        end += duration

    added = (period_start - start + end - period_end) // duration
    _LOGGER_DETAILS.debug(
        "%sCandidate %s-%s extends %s-%s by %d interval(s) close to its mean",
        INDENT_L2,
        relaxed["start"].strftime("%H:%M"),
        relaxed["end"].strftime("%H:%M"),
        period["start"].strftime("%H:%M"),
        period["end"].strftime("%H:%M"),
        added,
    )
    if not added:
        return period
    extension = {attr: relaxed[attr] for attr in RELAXATION_ATTRIBUTES if attr in relaxed}
    tz = period["start"].tzinfo
    extension |= {"start": start.astimezone(tz), "end": end.astimezone(tz), "period_interval_count": added}
    return merge_adjacent_periods(period, extension, merge_context=merge_context)


def _find_adjacent_or_overlapping(relaxed: dict, existing_periods: list[dict]) -> list[tuple[int, dict]]:
    """Find all periods that are adjacent to or overlapping with the relaxed period."""
    relaxed_start = relaxed["start"]
    relaxed_end = relaxed["end"]
    relaxed_start_utc = dt_util.as_utc(relaxed_start)
    relaxed_end_utc = dt_util.as_utc(relaxed_end)
    periods_to_merge = []

    for idx, existing in enumerate(existing_periods):
        existing_start = existing["start"]
        existing_end = existing["end"]
        existing_start_utc = dt_util.as_utc(existing_start)
        existing_end_utc = dt_util.as_utc(existing_end)

        # Check if adjacent (no gap) or overlapping
        is_adjacent = relaxed_end_utc == existing_start_utc or relaxed_start_utc == existing_end_utc
        is_overlapping = relaxed_start_utc < existing_end_utc and relaxed_end_utc > existing_start_utc

        if is_adjacent or is_overlapping:
            periods_to_merge.append((idx, existing))
            _LOGGER_DETAILS.debug(
                "%sPeriod %s-%s %s with existing period %s-%s",
                INDENT_L1,
                relaxed_start.strftime("%H:%M"),
                relaxed_end.strftime("%H:%M"),
                "overlaps" if is_overlapping else "is adjacent to",
                existing_start.strftime("%H:%M"),
                existing_end.strftime("%H:%M"),
            )

    return periods_to_merge


def touches_any_period(period: dict, periods: list[dict]) -> bool:
    """Return True when the period overlaps or touches one of the periods."""
    start, end = dt_util.as_utc(period["start"]), dt_util.as_utc(period["end"])
    return any(start <= dt_util.as_utc(other["end"]) and end >= dt_util.as_utc(other["start"]) for other in periods)


def resolve_period_overlaps(
    existing_periods: list[dict],
    new_relaxed_periods: list[dict],
    *,
    all_prices: list[dict],
    config: TibberPricesPeriodConfig,
    time: TibberPricesTimeService,
) -> list[dict]:
    """
    Add the periods a relaxation phase found to the ones found before.

    A relaxed candidate that neither overlaps nor touches an existing period is added as it is.
    One that does - partly, completely or by containing it - never replaces the existing period:
    the existing period only grows by the candidate's intervals that lie close in price to its own
    mean (`_extend_toward_candidate()`), and the rest of the candidate is dropped. Relaxation looks
    for more periods, so an extension never joins two periods: it stops one interval short of the
    neighbour.

    Args:
        existing_periods: All previously found periods (baseline + earlier relaxation phases)
        new_relaxed_periods: Periods found in the current relaxation phase
        all_prices: Raw interval data the extension reads prices from
        config: Period config (direction and thresholds)
        time: Time service for interval alignment

    Returns:
        All periods, sorted by start time.

    """
    _LOGGER_DETAILS.debug(
        "%sresolve_period_overlaps called: existing=%d, new=%d",
        INDENT_L0,
        len(existing_periods),
        len(new_relaxed_periods),
    )

    merged = sorted(existing_periods, key=lambda period: dt_util.as_utc(period["start"]))
    merge_context: dict[str, Any] | None = None

    for relaxed in sorted(new_relaxed_periods, key=lambda period: dt_util.as_utc(period["start"])):
        touching = _find_adjacent_or_overlapping(relaxed, merged)
        if not touching:
            merged.append(relaxed)
            merged.sort(key=lambda period: dt_util.as_utc(period["start"]))
            _LOGGER_DETAILS.debug(
                "%sAdded new period %s-%s (no overlap/adjacency)",
                INDENT_L1,
                relaxed["start"].strftime("%H:%M"),
                relaxed["end"].strftime("%H:%M"),
            )
            continue
        if merge_context is None and (merge_context := _build_raw_merge_context(all_prices, config, time=time)) is None:
            continue

        for idx, period in touching:
            merged[idx] = _extend_toward_candidate(
                period,
                relaxed,
                merge_context,
                left_limit=merged[idx - 1]["end"] if idx > 0 else None,
                right_limit=merged[idx + 1]["start"] if idx + 1 < len(merged) else None,
            )

    return merged
