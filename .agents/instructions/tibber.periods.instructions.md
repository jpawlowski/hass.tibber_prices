---
name: "Tibber Periods"
description: "Best and peak price period calculation: flex, min_distance, relaxation, outlier smoothing, day boundaries"
applyTo: "custom_components/tibber_prices/logic/period_handlers/**, custom_components/tibber_prices/coordinator/periods.py"
paths:
  - "custom_components/tibber_prices/logic/period_handlers/**"
  - "custom_components/tibber_prices/coordinator/periods.py"
---

# Period Calculation Instructions

**Procedure:** [`tibber-periods`](../skills/tibber-periods/SKILL.md) — load it to change or debug the best/peak
period calculation. The design and every filter in detail: [`PERIODS.md`](../../docs/development/PERIODS.md).

## Traps

- **Flex is a share of `|avg − ref|`; never bring back `max(|avg − ref|, |ref|)` as its base.** With positive prices
  the reference wins for peak price and on flat best-price days, the threshold crosses the daily mean, and
  min_distance alone cuts the period.
  Source: docs/development/decisions/20261123-period-flex-min-distance-relaxation.md
- **Keep the geometric flex bonus in `TibberPricesIntervalCriteria.geometric_flex`, never add it to `flex`.** It is a
  share of the former base on purpose, so configured bonus values keep their strength.
  Source: docs/development/decisions/20261123-period-flex-min-distance-relaxation.md
- **Cut min_distance only above `FLEX_SCALING_THRESHOLD` and only where the flex threshold passes it, never below
  `MIN_DISTANCE_SCALE_FLOOR`.** Cutting it by flex on every day loosens it where nothing conflicts, and without the
  floor very flat days produce phantom periods.
  Source: docs/development/decisions/20261123-period-flex-min-distance-relaxation.md
- **Relaxation steps a fixed `RELAXATION_FLEX_INCREMENT`, capped at 50 %; do not make it a percentage of the base or
  an option.** A percentage step escalates a high base flex to the cap within a few steps.
  Source: docs/development/decisions/20261123-period-flex-min-distance-relaxation.md
- **Outlier smoothing uses `CONTEXT_STABILITY_RATIO`, never flex.** Tied to flex, changing or relaxing flex silently
  changed which spikes were smoothed.
  Source: docs/development/decisions/20261229-period-outlier-neighbors-only.md
- **Judge an outlier by its neighbors only, never by a window that contains it, and without an exception for the end of
  the data.** With the candidate in the window, every large spike looks like a volatile neighborhood and rejects itself.
  Source: docs/development/decisions/20261229-period-outlier-neighbors-only.md
- **Pass `reverse_sort` to `filter_price_outliers()` for periods: peak price smooths only dips, best price only
  spikes.** A spike in the period's own direction already passes flex and min_distance; smoothing it can only cut the
  period in two.
  Source: docs/development/decisions/20261229-period-outlier-neighbors-only.md
- **Statistics and attributes read `_original_price`, never the smoothed `total`.** Smoothing only decides which
  intervals form a period; the prices users see must stay the real ones.
  Source: docs/development/decisions/20261229-period-outlier-neighbors-only.md
- **Gap tolerance covers flex too: an interval at most one `RELAXATION_FLEX_INCREMENT` outside flex that still meets
  min_distance is a gap, counted against `gap_count` together with level gaps.** Without it a single interval just below the threshold splits a period, and
  relaxation counts the halves as the periods it was asked for.
- **A relaxed candidate that overlaps, touches or contains a period only extends it, by intervals within
  `RELAXED_EXTENSION_REACH` of the period's mean and one interval short of the next period; never merge the candidate
  whole or drop it for containing the period.** Either way the result depended on how the candidates were cut.
  Source: docs/development/decisions/20261208-relaxation-extends-periods-by-price.md
- **A merged period takes the relaxation attributes of its larger part (`_apply_relaxation_of_larger_part()`), never
  the newer part's.** Otherwise one interval added at 50 % flex marks a period found at the configured flex relaxed.
  Source: docs/development/decisions/20261208-relaxation-extends-periods-by-price.md
- **Stop the shape extension at the neighbouring period (`left_limit`, `right_limit`).** Extended on its own, each
  period grows into the next, and overlapping periods count twice towards `min_periods`.
- **Judge each interval against its own day's reference (`ref_date = date_key`), not the period's start day.** A
  period across midnight would otherwise lend one day's threshold to the other.
  Source: docs/development/decisions/20261219-period-overnight-extreme.md
- **The overnight check against the previous day (before 06:00) does not apply on a day whose night comes within
  `OVERNIGHT_EXTREME_REACH` of the day's reference price, and a tomorrow-early peak holding tomorrow's maximum is never
  dropped as superseded.** Applied there, they remove the day's own cheapest or most expensive hours whenever the day
  is dearer or cheaper than the one before.
  Source: docs/development/decisions/20261219-period-overnight-extreme.md
- **Count a period towards `min_periods` only on the day it starts (`group_periods_by_start_day()`).** Counted on every
  day it touches, one period ending at 00:00 satisfies the next day, which then stops relaxing before it has a period of
  its own.
- **Read time and zone from the `time` service passed in, never `dt_util.now()`, `utcnow()`, `as_local()`,
  `start_of_local_day()` or `get_default_time_zone()`.** A time-travel view runs this code on a shifted clock, and
  Home Assistant's zone is UTC in Docker; either picks the wrong day. Pure conversions such as `dt_util.as_utc()` are
  fine. `script/architecture-check` enforces it (`script/hooks/period_handlers_clock.py`).
- **A setting that changes the result goes into `_compute_periods_hash()` in `periods.py`.** The calculator returns
  the cached periods while the hash matches, so a missing input keeps the old periods on screen.
- **Indent period log lines with the `INDENT_L0` … `INDENT_L5` constants, one level per nesting step.** The debug
  output of a run is read as a tree — run, day, flex step, overlap, period, segment — and an unindented line breaks it.
