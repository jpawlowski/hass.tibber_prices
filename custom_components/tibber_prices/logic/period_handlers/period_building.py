"""Period building and basic filtering logic."""

from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from custom_components.tibber_prices.logic.const import PRICE_LEVEL_CHEAP, PRICE_LEVEL_MAPPING, PRICE_LEVEL_VERY_CHEAP
from custom_components.tibber_prices.logic.price.volatility import calculate_coefficient_of_variation
from custom_components.tibber_prices.logic.time import as_utc

if TYPE_CHECKING:
    from custom_components.tibber_prices.logic.time import TimeSource

from .level_filtering import (
    calculate_effective_min_distance,
    calculate_flex_threshold,
    check_interval_criteria,
    check_level,
    compute_geometric_flex_bonus,
)
from .loggers import get_logger
from .types import (
    CROSS_DAY_EARLY_MORNING_HOUR,
    CROSS_DAY_MAX_BRIDGE_GAP_INTERVALS,
    CROSS_DAY_OVERNIGHT_VALIDATION_HOUR,
    CROSS_DAY_SUPERSESSION_START_HOUR,
    FLEX_GAP_MIN_QUALIFYING_RUN,
    OVERNIGHT_EXTREME_REACH,
    PEAK_MIN_PREMIUM_ABOVE_AVG_PCT,
    PERIOD_MAX_CV,
    RELAXATION_FLEX_INCREMENT,
    SUPERSESSION_PRICE_IMPROVEMENT_PCT,
    TibberPricesIntervalCriteria,
)

SUMMARY_PRICE_TOLERANCE = 0.0001  # Summary prices are rounded to four decimals

_LOGGER = get_logger(__name__)
_LOGGER_DETAILS = get_logger(__name__, details=True)

# Module-local log indentation (each module starts at level 0)
INDENT_L0 = ""  # Entry point / main function
NEGATIVE_CORE_NO_SHOULDER_INTERVALS = 8  # 2 hours at 15-min resolution


def split_intervals_by_day(
    all_prices: list[dict], *, time: TimeSource
) -> tuple[dict[date, list[dict]], dict[date, float]]:
    """Split intervals by day and calculate average price per day."""
    intervals_by_day: dict[date, list[dict]] = {}
    avg_price_by_day: dict[date, float] = {}

    for price_data in all_prices:
        dt = time.get_interval_time(price_data)
        if dt is None:
            continue
        date_key = dt.date()
        intervals_by_day.setdefault(date_key, []).append(price_data)

    for date_key, intervals in intervals_by_day.items():
        avg_price_by_day[date_key] = sum(float(p["total"]) for p in intervals) / len(intervals)

    return intervals_by_day, avg_price_by_day


def calculate_reference_prices(intervals_by_day: dict[date, list[dict]], *, reverse_sort: bool) -> dict[date, float]:
    """Calculate reference prices for each day (min for best, max for peak)."""
    ref_prices: dict[date, float] = {}
    for date_key, intervals in intervals_by_day.items():
        prices = [float(p["total"]) for p in intervals]
        ref_prices[date_key] = max(prices) if reverse_sort else min(prices)
    return ref_prices


def _trim_trailing_gaps(period: list[dict]) -> list[dict]:
    """Remove trailing gap-tolerance intervals from a period.

    Gap-tolerance intervals at the trailing edge of a period represent
    the transition out of the period (e.g., the first NORMAL interval
    after a sequence of EXPENSIVE ones, or the first price below the
    flex threshold).  Keeping them shifts the reported period end by up
    to gap_count intervals.  Interior gaps (surrounded by qualifying
    intervals on both sides) are kept because they represent brief dips
    within an otherwise continuous period.
    """
    while period and (period[-1].get("is_level_gap", False) or period[-1].get("is_flex_gap", False)):
        period = period[:-1]
    return period


def _within_flex_gap_reach(price: float, criteria: TibberPricesIntervalCriteria) -> bool:
    """Return True when the price would be in flex one relaxation step further out."""
    threshold = calculate_flex_threshold(criteria._replace(flex=abs(criteria.flex) + RELAXATION_FLEX_INCREMENT))
    return price >= threshold if criteria.reverse_sort else price <= threshold


def _build_period_interval(price_data: dict, *, time: TimeSource) -> dict | None:
    """Build the internal interval representation used by raw periods."""
    starts_at = time.get_interval_time(price_data)
    if starts_at is None:
        return None

    price_original = float(price_data.get("_original_price", price_data["total"]))
    return {
        "interval_hour": starts_at.hour,
        "interval_minute": starts_at.minute,
        "interval_time": f"{starts_at.hour:02d}:{starts_at.minute:02d}",
        "price": price_original,
        "interval_start": starts_at,
        "smoothing_was_impactful": False,
        "is_level_gap": False,
        "is_flex_gap": False,
        "geometric_bonus_applied": False,
    }


def _get_longest_negative_core_length(period: list[dict]) -> int:
    """Return the longest contiguous run of intervals with price <= 0."""
    longest = 0
    current = 0

    for interval in period:
        if float(interval.get("price", 0.0)) <= 0:
            current += 1
            longest = max(longest, current)
        else:
            current = 0

    return longest


def _collect_contiguous_best_price_side(
    interval_index: dict[datetime, dict],
    start_cursor: datetime,
    step: timedelta,
    *,
    max_intervals: int,
    time: TimeSource,
) -> list[dict]:
    """Collect directly adjacent favourable intervals on one side of a negative core.

    `interval_index` is keyed by UTC start and `start_cursor` is in UTC, so the steps
    stay a quarter hour apart in the repeated hour when the clocks go back.
    """
    for target_level in (PRICE_LEVEL_VERY_CHEAP, PRICE_LEVEL_CHEAP):
        additions: list[dict] = []
        cursor = start_cursor

        for _ in range(max_intervals):
            price_data = interval_index.get(cursor)
            if price_data is None or price_data.get("level") != target_level:
                break

            period_interval = _build_period_interval(price_data, time=time)
            if period_interval is None:
                break

            additions.append(period_interval)
            cursor += step

        if additions:
            if step < timedelta(0):
                additions.reverse()
            return additions

    return []


def _select_nearest_extensions(
    left_candidates: list[dict],
    right_candidates: list[dict],
    *,
    max_total_additions: int,
) -> tuple[list[dict], list[dict]]:
    """Select the nearest left/right additions until the target length is reached."""
    left_nearest = list(reversed(left_candidates))
    right_nearest = right_candidates.copy()
    selected_left_nearest: list[dict] = []
    selected_right: list[dict] = []
    prefer_left = bool(left_nearest)

    while max_total_additions > 0 and (left_nearest or right_nearest):
        if prefer_left and left_nearest:
            selected_left_nearest.append(left_nearest.pop(0))
            max_total_additions -= 1
        elif not prefer_left and right_nearest:
            selected_right.append(right_nearest.pop(0))
            max_total_additions -= 1
        elif left_nearest:
            selected_left_nearest.append(left_nearest.pop(0))
            max_total_additions -= 1
        elif right_nearest:
            selected_right.append(right_nearest.pop(0))
            max_total_additions -= 1

        prefer_left = not prefer_left

    return list(reversed(selected_left_nearest)), selected_right


def extend_negative_core_periods_for_min_length(
    periods: list[list[dict]],
    all_prices: list[dict],
    min_period_length: int,
    *,
    time: TimeSource,
) -> list[list[dict]]:
    """Locally extend short negative best-price cores into directly adjacent cheap shoulders.

    This rescue step is intentionally narrow:
    - only periods that already contain a negative/zero core are considered
    - only periods shorter than the configured minimum length are extended
    - only directly adjacent VERY_CHEAP/CHEAP intervals may be added
    - multi-hour negative blocks stay untouched to preserve a strict negative-only period
    """
    if not periods:
        return periods

    min_intervals = time.minutes_to_intervals(min_period_length)
    if min_intervals <= 0:
        return periods

    interval_index: dict[datetime, dict] = {}
    for price_data in all_prices:
        starts_at = time.get_interval_time(price_data)
        if starts_at is not None:
            interval_index[as_utc(starts_at)] = price_data

    interval_duration = time.get_interval_duration()
    extended_periods: list[list[dict]] = []

    for period in periods:
        negative_core_length = _get_longest_negative_core_length(period)
        if (
            negative_core_length == 0
            or negative_core_length >= NEGATIVE_CORE_NO_SHOULDER_INTERVALS
            or len(period) >= min_intervals
        ):
            extended_periods.append(period)
            continue

        period_start = period[0].get("interval_start")
        period_end = period[-1].get("interval_start")
        if period_start is None or period_end is None:
            extended_periods.append(period)
            continue

        needed_intervals = min_intervals - len(period)
        left_candidates = _collect_contiguous_best_price_side(
            interval_index,
            as_utc(period_start) - interval_duration,
            -interval_duration,
            max_intervals=needed_intervals,
            time=time,
        )
        right_candidates = _collect_contiguous_best_price_side(
            interval_index,
            as_utc(period_end) + interval_duration,
            interval_duration,
            max_intervals=needed_intervals,
            time=time,
        )

        selected_left, selected_right = _select_nearest_extensions(
            left_candidates,
            right_candidates,
            max_total_additions=needed_intervals,
        )

        if selected_left or selected_right:
            extended_periods.append([*selected_left, *period, *selected_right])
        else:
            extended_periods.append(period)

    return extended_periods


def _days_with_overnight_extreme(
    all_prices: list[dict],
    price_context: dict[str, Any],
    *,
    reverse_sort: bool,
    time: TimeSource,
) -> set[date]:
    """
    Return the days whose night comes close to the day's reference price (daily minimum or maximum).

    "Close" is within `OVERNIGHT_EXTREME_REACH` of the day's span. The night of such a day is its
    own valley (best price) or peak (peak price), not a level shift against the previous day, so
    the overnight cross-day check must not apply to it.
    """
    ref_prices = price_context["ref_prices"]
    avg_prices = price_context["avg_prices"]
    best_night_price: dict[date, float] = {}
    for price_data in all_prices:
        starts_at = time.get_interval_time(price_data)
        if starts_at is None or starts_at.hour >= CROSS_DAY_OVERNIGHT_VALIDATION_HOUR:
            continue
        day = starts_at.date()
        if day not in ref_prices or day not in avg_prices:
            continue
        price = float(price_data.get("_original_price", price_data["total"]))
        previous = best_night_price.get(day)
        if previous is None or (price > previous if reverse_sort else price < previous):
            best_night_price[day] = price
    return {
        day
        for day, price in best_night_price.items()
        if abs(price - ref_prices[day]) <= OVERNIGHT_EXTREME_REACH * abs(avg_prices[day] - ref_prices[day])
    }


def build_periods(
    all_prices: list[dict],
    price_context: dict[str, Any],
    *,
    reverse_sort: bool,
    level_filter: str | None = None,
    gap_count: int = 0,
    time: TimeSource,
    time_range: tuple[datetime, datetime] | None = None,
) -> list[list[dict]]:
    """
    Build periods, allowing periods to cross midnight (day boundary).

    Periods can span multiple days. Each interval is evaluated against the reference
    price (min/max) and average price of its own day. This ensures fair filtering
    criteria even when periods cross midnight, where prices can jump significantly
    due to different forecasting uncertainty (prices at day end vs. day start).

    Args:
        all_prices: All price data points
        price_context: Dict with ref_prices, avg_prices, flex, min_distance_from_avg
        reverse_sort: True for peak price (high prices), False for best price (low prices)
        level_filter: Level filter string ("cheap", "expensive", "any", None)
        gap_count: Number of allowed consecutive gap intervals inside a period: intervals deviating by
            exactly 1 level step, or outside flex by at most one relaxation step while meeting min_distance
        time: TimeSource instance (required)
        time_range: Optional (start_inclusive, end_exclusive) window. When set, only intervals
            within [start, end) are considered as period candidates. Reference prices
            (from price_context) remain day-wide and are unaffected by this filter.
            Used by Phase 4 segment forcing to restrict detection to one segment side.

    """
    ref_prices = price_context["ref_prices"]
    avg_prices = price_context["avg_prices"]
    flex = price_context["flex"]
    min_distance_from_avg = price_context["min_distance_from_avg"]
    geometric_extra_flex: float = float(price_context.get("geometric_extra_flex", 0.0))
    day_patterns_by_date: dict[date, dict[str, Any]] | None = price_context.get("day_patterns_by_date")

    # Calculate level_order if level_filter is active
    level_order = None
    level_filter_active = False
    if level_filter and level_filter.lower() != "any":
        level_order = PRICE_LEVEL_MAPPING.get(level_filter.upper(), 0)
        level_filter_active = True
        filter_direction = "≥" if reverse_sort else "≤"
        gap_info = f", gap_tolerance={gap_count}" if gap_count > 0 else ""
        _LOGGER_DETAILS.debug(
            "%sLevel filter active: %s (order %s, require interval level %s filter level%s)",
            INDENT_L0,
            level_filter.upper(),
            level_order,
            filter_direction,
            gap_info,
        )
    else:
        status = "RELAXED to ANY" if (level_filter and level_filter.lower() == "any") else "DISABLED (not configured)"
        _LOGGER_DETAILS.debug("%sLevel filter: %s (accepting all levels)", INDENT_L0, status)

    periods: list[list[dict]] = []
    current_period: list[dict] = []
    consecutive_gaps = 0
    qualifying_run = 0
    intervals_checked = 0
    intervals_filtered_by_level = 0
    intervals_filtered_by_flex = 0
    intervals_filtered_by_min_distance = 0

    # Pre-compute criteria per day (flex/min_distance/reverse_sort are constant throughout;
    # only ref_price and avg_price vary by day — max 3 entries: yesterday/today/tomorrow)
    criteria_by_day: dict[date, TibberPricesIntervalCriteria] = {
        day: TibberPricesIntervalCriteria(
            ref_price=ref_prices[day],
            avg_price=avg_prices[day],
            flex=flex,
            min_distance_from_avg=min_distance_from_avg,
            reverse_sort=reverse_sort,
        )
        for day in ref_prices
    }
    overnight_extreme_days = _days_with_overnight_extreme(
        all_prices, price_context, reverse_sort=reverse_sort, time=time
    )
    # Log scaled min_distance once per day (outside geometric zones), not per interval
    for day, day_criteria in criteria_by_day.items():
        day_min_distance = calculate_effective_min_distance(day_criteria, calculate_flex_threshold(day_criteria))
        if day_min_distance < abs(min_distance_from_avg):
            _LOGGER_DETAILS.debug(
                "%sDay %s: min_distance %.2f%% → %.2f%% (flex %.1f%%, avg %.4f, low prices or flex passes it)",
                INDENT_L0,
                day,
                abs(min_distance_from_avg),
                day_min_distance,
                abs(flex) * 100,
                day_criteria.avg_price,
            )
    utc_range = (as_utc(time_range[0]), as_utc(time_range[1])) if time_range is not None else None
    for price_data in all_prices:
        starts_at = time.get_interval_time(price_data)
        if starts_at is None:
            continue

        # Filter by time range if specified (Phase 4 segment forcing)
        if utc_range is not None and not (utc_range[0] <= as_utc(starts_at) < utc_range[1]):
            continue

        date_key = starts_at.date()

        # Use smoothed price for criteria checks (flex/distance)
        # but preserve original price for period data
        price_for_criteria = float(price_data["total"])  # Smoothed if this interval was an outlier
        price_original = float(price_data.get("_original_price", price_data["total"]))

        intervals_checked += 1

        # CRITICAL: Always use reference price from the interval's own day
        # Each interval must meet the criteria of its own day, not the period start day.
        # This ensures fair filtering even when periods cross midnight, where prices
        # can jump significantly (last intervals of a day have more risk buffer than
        # first intervals of next day, as they're set with different uncertainty levels).
        ref_date = date_key

        # Check flex and minimum distance criteria (using smoothed price and interval's own day reference)
        criteria = criteria_by_day[ref_date]

        # Compute geometric flex bonus if pattern-aware expansion is enabled.
        # Best-price days with a negative daily minimum are handled by the dedicated
        # negative-core logic; applying a day-wide geometric valley bonus there would
        # reintroduce broad positive shoulders around a negative core.
        geo_bonus = 0.0
        if (
            geometric_extra_flex > 0
            and day_patterns_by_date is not None
            and not (not reverse_sort and criteria.ref_price < 0)
        ):
            day_pattern_for_date = day_patterns_by_date.get(ref_date)
            geo_bonus = compute_geometric_flex_bonus(
                starts_at,
                day_pattern_for_date,
                extra_flex=geometric_extra_flex,
                reverse_sort=reverse_sort,
            )

        effective_criteria = criteria._replace(geometric_flex=geo_bonus)
        in_flex, meets_min_distance = check_interval_criteria(price_for_criteria, effective_criteria)

        # Cross-day boundary validation (symmetric for best AND peak periods):
        # Overnight intervals (00:00-05:59) must ALSO qualify against the previous
        # day's reference price, unless the night holds their own day's extreme.
        # This prevents day-boundary artifacts in BOTH directions:
        #
        # PEAK example: A 30ct interval becomes "peak" against tomorrow's lower max (35ct)
        #   but wasn't peak against today's higher max (39ct).
        # BEST example (flex 50%): today min 5ct, avg 9ct → flex allows ≤7ct; yesterday
        #   min 4ct, avg 7ct → flex allows ≤5.5ct. A 6.5ct interval just after midnight
        #   qualifies against today but not against yesterday.
        #
        # In both cases the apparent "extreme" is just a relative shift between adjacent
        # days, not a genuine outlier worth reporting.
        is_boundary_artifact = False
        if in_flex and starts_at.hour < CROSS_DAY_OVERNIGHT_VALIDATION_HOUR and date_key not in overnight_extreme_days:
            prev_day = date_key - timedelta(days=1)
            prev_criteria = criteria_by_day.get(prev_day)
            if prev_criteria is not None:
                prev_effective = prev_criteria._replace(geometric_flex=geo_bonus)
                in_prev_flex, _ = check_interval_criteria(price_for_criteria, prev_effective)
                if not in_prev_flex:
                    # Fails against previous day → boundary artifact, treat as not in flex
                    # (counted as filtered by flex just below); gap tolerance must not bridge it
                    in_flex = False
                    is_boundary_artifact = True

        # Track why intervals are filtered
        if not in_flex:
            intervals_filtered_by_flex += 1
        if not meets_min_distance:
            intervals_filtered_by_min_distance += 1

        # If this interval was smoothed, check if smoothing actually made a difference
        smoothing_was_impactful = False
        if price_data.get("_smoothed", False):
            # Check if original price would have passed the same criteria
            in_flex_original, meets_min_distance_original = check_interval_criteria(price_original, effective_criteria)
            # Smoothing was impactful if original would have failed but smoothed passed
            smoothing_was_impactful = (in_flex and meets_min_distance) and not (
                in_flex_original and meets_min_distance_original
            )

        # Level filter: Check if interval meets level requirement with gap tolerance
        meets_level, level_one_step_off = check_level(price_data, level_order, reverse_sort=reverse_sort)
        gap_allowed = bool(current_period) and consecutive_gaps < gap_count
        is_level_gap = not meets_level and level_one_step_off and gap_allowed
        is_flex_gap = (
            not in_flex
            and not is_boundary_artifact
            and gap_allowed
            and (consecutive_gaps > 0 or qualifying_run >= FLEX_GAP_MIN_QUALIFYING_RUN)
            and _within_flex_gap_reach(price_for_criteria, effective_criteria)
        )
        if not (meets_level or is_level_gap):
            intervals_filtered_by_level += 1

        if (in_flex or is_flex_gap) and meets_min_distance and (meets_level or is_level_gap):
            if is_level_gap or is_flex_gap:
                consecutive_gaps += 1
                qualifying_run = 0
            else:
                consecutive_gaps = 0
                qualifying_run += 1
            current_period.append(
                {
                    "interval_hour": starts_at.hour,
                    "interval_minute": starts_at.minute,
                    "interval_time": f"{starts_at.hour:02d}:{starts_at.minute:02d}",
                    "price": price_original,  # Use original price in period data
                    "interval_start": starts_at,
                    # Only True if smoothing changed whether the interval qualified for period inclusion
                    "smoothing_was_impactful": smoothing_was_impactful,
                    "is_level_gap": is_level_gap,
                    "is_flex_gap": is_flex_gap,
                    "geometric_bonus_applied": geo_bonus > 0,  # True if interval is in geometric zone
                }
            )
        elif current_period:
            # Criteria no longer met, end current period.
            # Trim trailing gap-tolerance intervals: these sit at the boundary
            # between the period's price level and the next, and would shift
            # the period end by up to gap_count intervals.
            current_period = _trim_trailing_gaps(current_period)
            if current_period:
                periods.append(current_period)
            current_period = []
            consecutive_gaps = 0
            qualifying_run = 0

    # Add final period if exists
    if current_period:
        current_period = _trim_trailing_gaps(current_period)
        if current_period:
            periods.append(current_period)

    # Log detailed filter statistics
    if intervals_checked > 0:
        _LOGGER_DETAILS.debug(
            "%sFilter statistics: %d intervals checked",
            INDENT_L0,
            intervals_checked,
        )
        if intervals_filtered_by_flex > 0:
            flex_pct = (intervals_filtered_by_flex / intervals_checked) * 100
            _LOGGER_DETAILS.debug(
                "%s  Filtered by FLEX (price too far from ref): %d/%d (%.1f%%)",
                INDENT_L0,
                intervals_filtered_by_flex,
                intervals_checked,
                flex_pct,
            )
        if intervals_filtered_by_min_distance > 0:
            distance_pct = (intervals_filtered_by_min_distance / intervals_checked) * 100
            _LOGGER_DETAILS.debug(
                "%s  Filtered by MIN_DISTANCE (price too close to avg): %d/%d (%.1f%%)",
                INDENT_L0,
                intervals_filtered_by_min_distance,
                intervals_checked,
                distance_pct,
            )
        if level_filter_active and intervals_filtered_by_level > 0:
            level_pct = (intervals_filtered_by_level / intervals_checked) * 100
            _LOGGER_DETAILS.debug(
                "%s  Filtered by LEVEL (wrong price level): %d/%d (%.1f%%)",
                INDENT_L0,
                intervals_filtered_by_level,
                intervals_checked,
                level_pct,
            )

    return periods


def filter_periods_by_min_length(
    periods: list[list[dict]], min_period_length: int, *, time: TimeSource
) -> list[list[dict]]:
    """Filter periods to only include those meeting the minimum length requirement."""
    min_intervals = time.minutes_to_intervals(min_period_length)
    return [period for period in periods if len(period) >= min_intervals]


def add_interval_ends(periods: list[list[dict]], *, time: TimeSource) -> None:
    """Add interval_end to each interval in-place."""
    for period in periods:
        for interval in period:
            start = interval.get("interval_start")
            if start:
                interval["interval_end"] = time.get_interval_end(start)


def filter_periods_by_end_date(periods: list[list[dict]], *, time: TimeSource) -> list[list[dict]]:
    """
    Filter periods to keep only relevant ones for yesterday, today, and tomorrow.

    Keep periods that:
    - End yesterday or later (>= start of yesterday)

    This removes:
    - Periods that ended before yesterday (day-before-yesterday or earlier)

    Rationale: Coordinator caches periods for yesterday/today/tomorrow so that:
    - Binary sensors can filter for today+tomorrow (current/next periods)
    - Services can access yesterday's periods when user requests "yesterday" data
    """
    now = time.now()
    # Calculate start of yesterday (midnight yesterday)
    yesterday_start = time.start_of_local_day(now) - time.get_interval_duration() * 96  # 96 intervals = 24 hours

    filtered = []
    for period in periods:
        if not period:
            continue

        # Get the end time of the period (last interval's end)
        last_interval = period[-1]
        period_end = last_interval.get("interval_end")

        if not period_end:
            continue

        # Keep if period ends yesterday or later
        if as_utc(period_end) >= as_utc(yesterday_start):
            filtered.append(period)

    return filtered


def _categorize_periods_for_supersession(
    period_summaries: list[dict],
    today: date,
    tomorrow: date,
    late_hour_threshold: int,
    early_hour_limit: int,
) -> tuple[list[dict], list[dict], list[dict]]:
    """Categorize periods into today-late, tomorrow-early, and other."""
    today_late: list[dict] = []
    tomorrow_early: list[dict] = []
    other: list[dict] = []

    for period in period_summaries:
        period_start = period.get("start")
        period_end = period.get("end")

        if not period_start or not period_end:
            other.append(period)
        # Today late-night periods: START today at or after late_hour_threshold (e.g., 20:00)
        # Note: period_end could be tomorrow (e.g., 23:30-00:00 spans midnight)
        elif period_start.date() == today and period_start.hour >= late_hour_threshold:
            today_late.append(period)
        # Tomorrow early-morning periods: START tomorrow before early_hour_limit (e.g., 08:00)
        elif period_start.date() == tomorrow and period_start.hour < early_hour_limit:
            tomorrow_early.append(period)
        else:
            other.append(period)

    return today_late, tomorrow_early, other


def _filter_superseded_today_periods(
    today_late_periods: list[dict],
    best_tomorrow: dict,
    best_tomorrow_price: float,
    improvement_threshold: float,
) -> list[dict]:
    """Filter today periods that are superseded by a better tomorrow period."""
    kept: list[dict] = []

    for today_period in today_late_periods:
        today_price = today_period.get("price_mean")

        if today_price is None:
            kept.append(today_period)
            continue

        # Calculate how much better tomorrow is (as percentage)
        improvement_pct = ((today_price - best_tomorrow_price) / today_price * 100) if today_price > 0 else 0

        _LOGGER.debug(
            "Supersession check: Today %s-%s (%.4f) vs Tomorrow %s-%s (%.4f) = %.1f%% improvement (threshold: %.1f%%)",
            today_period["start"].strftime("%H:%M"),
            today_period["end"].strftime("%H:%M"),
            today_price,
            best_tomorrow["start"].strftime("%H:%M"),
            best_tomorrow["end"].strftime("%H:%M"),
            best_tomorrow_price,
            improvement_pct,
            improvement_threshold,
        )

        if improvement_pct >= improvement_threshold:
            _LOGGER.info(
                "Period superseded: Today %s-%s (%.2f) replaced by Tomorrow %s-%s (%.2f, %.1f%% better)",
                today_period["start"].strftime("%H:%M"),
                today_period["end"].strftime("%H:%M"),
                today_price,
                best_tomorrow["start"].strftime("%H:%M"),
                best_tomorrow["end"].strftime("%H:%M"),
                best_tomorrow_price,
                improvement_pct,
            )
        else:
            kept.append(today_period)

    return kept


def _filter_best_superseded_periods(
    today_late: list[dict],
    tomorrow_early: list[dict],
    other: list[dict],
    improvement_threshold: float,
) -> list[dict]:
    """Filter best-price today-late periods superseded by cheaper tomorrow alternatives."""
    if not tomorrow_early:
        return other + today_late + tomorrow_early

    # Find the cheapest tomorrow early period
    best_tomorrow = min(tomorrow_early, key=lambda p: p.get("price_mean", float("inf")))
    best_tomorrow_price = best_tomorrow.get("price_mean")

    if best_tomorrow_price is None:
        return other + today_late + tomorrow_early

    kept_today = _filter_superseded_today_periods(
        today_late,
        best_tomorrow,
        best_tomorrow_price,
        improvement_threshold,
    )

    return other + kept_today + tomorrow_early


def _holds_day_max(period: dict) -> bool:
    """Return True when the period contains its own day's highest price."""
    price, day_price = period.get("price_max"), period.get("day_price_max")
    return price is not None and day_price is not None and abs(price - day_price) <= SUMMARY_PRICE_TOLERANCE


def _filter_peak_superseded_periods(
    today_late: list[dict],
    tomorrow_early: list[dict],
    other: list[dict],
    improvement_threshold: float,
) -> list[dict]:
    """
    Filter peak-price tomorrow-early periods that are artifacts of day-boundary reclassification.

    If today has a genuine late-night peak and tomorrow's early-morning "peak" is
    significantly LOWER in price, the tomorrow period is a cross-day artifact:
    the same overnight prices are classified differently because they sit near
    a different day's maximum. A period holding tomorrow's own highest price is
    no artifact and stays.

    """
    if not today_late or not tomorrow_early:
        return other + today_late + tomorrow_early

    # Find the strongest today late peak (highest mean price)
    best_today_peak = max(today_late, key=lambda p: p.get("price_mean", 0))
    best_today_price = best_today_peak.get("price_mean")

    if best_today_price is None or best_today_price <= 0:
        return other + today_late + tomorrow_early

    kept_tomorrow: list[dict] = []
    for tomorrow_period in tomorrow_early:
        tomorrow_price = tomorrow_period.get("price_mean")

        if tomorrow_price is None or _holds_day_max(tomorrow_period):
            kept_tomorrow.append(tomorrow_period)
            continue

        # How much LOWER is tomorrow's peak vs today's peak? (as percentage)
        price_drop_pct = ((best_today_price - tomorrow_price) / best_today_price * 100) if best_today_price > 0 else 0

        if price_drop_pct >= improvement_threshold:
            _LOGGER.info(
                "Peak supersession: Tomorrow %s-%s (%.2f) is %.1f%% below today's peak %s-%s (%.2f) → filtered as artifact",
                tomorrow_period["start"].strftime("%H:%M"),
                tomorrow_period["end"].strftime("%H:%M"),
                tomorrow_price,
                price_drop_pct,
                best_today_peak["start"].strftime("%H:%M"),
                best_today_peak["end"].strftime("%H:%M"),
                best_today_price,
            )
        else:
            kept_tomorrow.append(tomorrow_period)

    return other + today_late + kept_tomorrow


def filter_superseded_periods(
    period_summaries: list[dict],
    *,
    time: TimeSource,
    reverse_sort: bool,
) -> list[dict]:
    """
    Filter out cross-day periods that are artifacts of day-boundary price reclassification.

    For BEST PRICE (reverse_sort=False):
    When tomorrow's data becomes available, some late-night periods that were found
    through relaxation may no longer make sense. If tomorrow has a significantly
    better (cheaper) period in the early morning, the late-night today period is obsolete.

    For PEAK PRICE (reverse_sort=True):
    Inverted logic: tomorrow's early-morning periods that are significantly LOWER
    than today's late-night peak are cross-day artifacts. Overnight prices often
    qualify as "peak" against tomorrow's (lower) daily max, but don't represent
    genuine high-price windows when viewed across the day boundary.

    """
    _LOGGER.debug(
        "filter_superseded_periods called: %d periods, reverse_sort=%s",
        len(period_summaries) if period_summaries else 0,
        reverse_sort,
    )

    if not period_summaries:
        return period_summaries

    now = time.now()
    today = now.date()
    tomorrow = today + timedelta(days=1)

    # Categorize periods
    today_late, tomorrow_early, other = _categorize_periods_for_supersession(
        period_summaries,
        today,
        tomorrow,
        CROSS_DAY_SUPERSESSION_START_HOUR,
        CROSS_DAY_EARLY_MORNING_HOUR,
    )

    _LOGGER.debug(
        "Supersession categorization: today_late=%d, tomorrow_early=%d, other=%d",
        len(today_late),
        len(tomorrow_early),
        len(other),
    )

    if reverse_sort:
        # PEAK: Filter tomorrow-early periods superseded by today-late peaks
        result = _filter_peak_superseded_periods(
            today_late,
            tomorrow_early,
            other,
            SUPERSESSION_PRICE_IMPROVEMENT_PCT,
        )
    else:
        # BEST: Filter today-late periods superseded by cheaper tomorrow alternatives
        result = _filter_best_superseded_periods(
            today_late,
            tomorrow_early,
            other,
            SUPERSESSION_PRICE_IMPROVEMENT_PCT,
        )

    result.sort(key=lambda p: as_utc(p.get("start") or time.now()))
    return result


def filter_weak_peak_periods(
    period_summaries: list[dict],
    avg_prices: dict,
    *,
    time: TimeSource,
) -> list[dict]:
    """
    Filter peak periods whose mean price is barely above the daily average.

    A genuine peak period should have prices meaningfully above the daily average.
    Periods that are only marginally above average are typically cross-day artifacts
    where overnight prices qualify as "peak" against a low daily maximum.

    Safety: At least one period per day is always preserved (the one with the
    highest premium above average). This prevents removing all peaks on flat days.

    Only applies to peak periods. Best-price filtering is not needed because
    cheap periods near the daily average are still useful for scheduling.

    """
    if not period_summaries:
        return period_summaries

    # Calculate premium for each period and group by day
    period_premiums: list[tuple[dict, float, date]] = []
    for period in period_summaries:
        period_mean = period.get("price_mean")
        period_start = period.get("start")

        if period_mean is None or period_start is None:
            period_premiums.append((period, float("inf"), date.min))
            continue

        day_key = period_start.date()
        daily_avg = avg_prices.get(day_key) or avg_prices.get(str(day_key))

        if daily_avg is None or daily_avg <= 0:
            period_premiums.append((period, float("inf"), day_key))
            continue

        # For overnight/morning periods (before 06:00), use the HIGHER of
        # current day and previous day averages. This prevents overnight prices
        # from appearing as "peaks" when tomorrow's average is lower due to
        # midday valleys (e.g., solar surplus). A genuine peak must be high
        # relative to BOTH days' price landscape.
        effective_avg = daily_avg
        if period_start.hour < CROSS_DAY_OVERNIGHT_VALIDATION_HOUR:
            prev_day = day_key - timedelta(days=1)
            prev_avg = avg_prices.get(prev_day) or avg_prices.get(str(prev_day))
            if prev_avg is not None and prev_avg > daily_avg:
                effective_avg = prev_avg
                _LOGGER_DETAILS.debug(
                    "%sWeak peak check: Period %s uses prev-day avg %.4f instead of %.4f (overnight cross-day)",
                    INDENT_L0,
                    period_start.strftime("%H:%M"),
                    prev_avg,
                    daily_avg,
                )

        premium_pct = ((period_mean - effective_avg) / effective_avg) * 100
        period_premiums.append((period, premium_pct, day_key))

    # Find the best (highest premium) period per day
    best_per_day: dict[date, float] = {}
    for _period, premium, day in period_premiums:
        if day not in best_per_day or premium > best_per_day[day]:
            best_per_day[day] = premium

    # Filter: keep periods that pass threshold OR are the best for their day
    kept: list[dict] = []
    removed = 0
    for period, premium, day in period_premiums:
        is_best_for_day = premium >= best_per_day.get(day, float("-inf"))

        if premium >= PEAK_MIN_PREMIUM_ABOVE_AVG_PCT:
            kept.append(period)
        elif is_best_for_day:
            # Preserve at least one period per day even if below threshold
            kept.append(period)
            _LOGGER_DETAILS.debug(
                "%sWeak peak preserved (best for day %s): premium=%.1f%% < threshold=%.1f%%",
                INDENT_L0,
                day,
                premium,
                PEAK_MIN_PREMIUM_ABOVE_AVG_PCT,
            )
        else:
            period_start = period.get("start")
            _LOGGER.info(
                "Weak peak filtered: Period %s-%s mean=%.2f is only %.1f%% above daily avg (need ≥%.1f%%)",
                period_start.strftime("%H:%M") if period_start else "?",
                period["end"].strftime("%H:%M") if period.get("end") else "?",
                period.get("price_mean", 0),
                premium,
                PEAK_MIN_PREMIUM_ABOVE_AVG_PCT,
            )
            removed += 1

    if removed > 0:
        _LOGGER.info(
            "Weak peak filter: %d/%d periods kept (removed %d below %.0f%% premium threshold)",
            len(kept),
            len(period_summaries),
            removed,
            PEAK_MIN_PREMIUM_ABOVE_AVG_PCT,
        )

    return kept


def _gap_spans_midnight(a_end: datetime, b_start: datetime) -> bool:
    """
    Check if the gap between two periods spans a midnight boundary.

    Uses the last covered moment of period A (end - 1 minute, since end is
    exclusive) to determine the calendar day.  Returns True when A's last
    interval is on a different (earlier) date than B's first interval.

    Examples:
      A ends 00:00 (last interval 23:45 same day), B starts 00:15 → True
      A ends 23:30, B starts 00:00 next day → True
      A ends 21:30, B starts 22:00 same day → False

    """
    a_last_moment = a_end - timedelta(minutes=1)
    return a_last_moment.date() < b_start.date()


def _collect_period_prices(
    period_start: datetime,
    period_end: datetime,
    price_lookup: dict[datetime, dict],
    interval_duration: timedelta,
) -> list[float]:
    """Collect prices within a time range from the price lookup, keyed and stepped in UTC."""
    prices: list[float] = []
    current = as_utc(period_start)
    end = as_utc(period_end)
    while current < end:
        price_data = price_lookup.get(current)
        if price_data:
            prices.append(float(price_data["total"]))
        current = current + interval_duration
    return prices


def _build_bridged_period(
    period_a: dict,
    period_b: dict,
    combined_prices: list[float],
    combined_cv: float,
    gap_intervals: int,
) -> dict:
    """Create a merged period dict from two bridged periods with updated statistics."""
    bridged = period_a.copy()
    bridged["end"] = period_b["end"]
    bridged["duration_minutes"] = int((as_utc(period_b["end"]) - as_utc(period_a["start"])).total_seconds() / 60)
    bridged["period_interval_count"] = len(combined_prices)
    bridged["cross_day_bridged"] = True
    bridged["cross_day_bridge_gap_intervals"] = gap_intervals

    # Recalculate price statistics for the combined period
    bridged["price_min"] = min(combined_prices)
    bridged["price_max"] = max(combined_prices)
    bridged["price_mean"] = sum(combined_prices) / len(combined_prices)
    bridged["price_spread"] = bridged["price_max"] - bridged["price_min"]
    bridged["price_coefficient_variation_percent"] = round(combined_cv, 1)

    return bridged


def extend_periods_across_midnight(
    period_summaries: list[dict],
    all_prices: list[dict],
    price_context: dict[str, Any],
    *,
    time: TimeSource,
    reverse_sort: bool,
) -> list[dict]:
    """
    Bridge periods across midnight when separated by a small gap.

    When two independently qualifying periods exist on either side of midnight,
    separated only by a few non-qualifying intervals (typically caused by per-day
    reference price changes at the day boundary), merge them into a single period.

    Key principle: requires evidence on BOTH sides of midnight.
    A period ending at 21:30 will NOT be bridged — it ended because prices
    changed, not because of midnight.  Only genuine midnight-split periods
    (where favorable conditions continue on both sides) are merged.

    Example: Best price period 22:00-23:45 today + period 00:15-03:00 tomorrow
    → Bridged into 22:00-03:00 (if gap ≤ 4 intervals and CV passes).

    Rules:
    - Requires periods on BOTH sides of the midnight boundary
    - Gap between periods must be ≤ CROSS_DAY_MAX_BRIDGE_GAP_INTERVALS (4 = 1 hour)
    - Quality Gate (CV check) applies to the merged period

    Args:
        period_summaries: List of period summary dicts (already processed)
        all_prices: All price intervals including tomorrow
        price_context: Dict with ref_prices, avg_prices, flex, min_distance_from_avg
        time: Time service instance
        reverse_sort: True for peak price, False for best price

    Returns:
        Updated list of period summaries with bridges applied

    """
    if not period_summaries or len(period_summaries) < 2 or not all_prices:
        return period_summaries

    # Build price lookup by timestamp
    price_lookup: dict[datetime, dict] = {}
    for price_data in all_prices:
        interval_time = time.get_interval_time(price_data)
        if interval_time:
            price_lookup[as_utc(interval_time)] = price_data

    now = time.now()
    interval_duration = time.get_interval_duration()

    # Sort periods by start time for pairwise comparison
    sorted_periods = sorted(period_summaries, key=lambda p: as_utc(p.get("start") or now))

    result: list[dict] = []
    skip_indices: set[int] = set()

    for i, period_a in enumerate(sorted_periods):
        if i in skip_indices:
            continue

        # Try to bridge with the next period
        if i + 1 < len(sorted_periods):
            period_b = sorted_periods[i + 1]
            a_end = period_a.get("end")
            b_start = period_b.get("start")

            if (
                a_end
                and b_start
                and _gap_spans_midnight(a_end, b_start)
                and as_utc(b_start) >= as_utc(a_end)  # No overlap
            ):
                gap = as_utc(b_start) - as_utc(a_end)
                gap_intervals = int(gap.total_seconds() / interval_duration.total_seconds())

                if gap_intervals <= CROSS_DAY_MAX_BRIDGE_GAP_INTERVALS:
                    # Collect all prices from A.start through B.end (including gap)
                    combined_prices = _collect_period_prices(
                        period_a["start"],
                        period_b["end"],
                        price_lookup,
                        interval_duration,
                    )

                    if combined_prices:
                        combined_cv = calculate_coefficient_of_variation(combined_prices)

                        if combined_cv is not None and combined_cv <= PERIOD_MAX_CV:
                            bridged = _build_bridged_period(
                                period_a,
                                period_b,
                                combined_prices,
                                combined_cv,
                                gap_intervals,
                            )
                            _LOGGER.info(
                                "Cross-day bridge: Merged %s-%s + %s-%s → %s-%s (gap=%d intervals, CV=%.1f%%)",
                                period_a["start"].strftime("%H:%M"),
                                period_a["end"].strftime("%H:%M"),
                                period_b["start"].strftime("%H:%M"),
                                period_b["end"].strftime("%H:%M"),
                                bridged["start"].strftime("%H:%M"),
                                bridged["end"].strftime("%H:%M"),
                                gap_intervals,
                                combined_cv,
                            )
                            result.append(bridged)
                            skip_indices.add(i + 1)
                            continue

                        _LOGGER_DETAILS.debug(
                            "%sCross-day bridge rejected %s-%s + %s-%s: CV=%.1f%% > %.1f%%",
                            INDENT_L0,
                            period_a["start"].strftime("%H:%M"),
                            period_a["end"].strftime("%H:%M"),
                            period_b["start"].strftime("%H:%M"),
                            period_b["end"].strftime("%H:%M"),
                            combined_cv or 0,
                            PERIOD_MAX_CV,
                        )

        result.append(period_a)

    return result
