---
id: 20261206-period-outlier-smoothing-direction
status: accepted
supersedes: 20261123-period-outlier-smoothing
rule: .agents/instructions/tibber.periods.instructions.md
---

# Outlier smoothing for periods only against the period's direction

## Context

Smoothing exists so that a single interval does not cut a period in two. It smoothed spikes in both directions, but
the flex and min_distance tests are monotone in the price, and the reference prices come from the unsmoothed day. A
spike in the period's own direction, such as an upward spike during a peak, already passes both tests; pulling it
towards the trend can only make it fail. On 6 December 2026 that cut a peak in two: 20:00 at 57.79 ct was smoothed to
55.39 ct inside a 56–58 ct evening peak, and the period ended at 19:30 with a separate 20:15–20:45 period after it.

## Decision

`filter_price_outliers()` takes `reverse_sort`. For peak price it smooths only dips below the trend, for best price
only spikes above it; with `None` it smooths both directions, as the service actions still do. Everything else stays
as before: `outlier_filtering.py` predicts each interval from a local linear regression over its neighbours, flags it
outside an adaptive confidence band (`CONFIDENCE_LEVEL_MIN` … `CONFIDENCE_LEVEL_MAX`, from the day's CV), keeps
asymmetric moves (`SYMMETRY_THRESHOLD`), rejects zigzag clusters (`RELATIVE_VOLATILITY_THRESHOLD`) and smooths only
when the context is stable within the fixed `CONTEXT_STABILITY_RATIO` (15 % of the price before). The original price
stays in `_original_price`, and every statistic uses it.

## Consequences

Smoothing can now only add intervals to a period, never remove one. A single extreme interval in the period's
direction can lengthen a period by one interval at its edge; that interval's price is real, so this is accepted.
Trends survive, detection does not depend on flex, and smoothing affects only which intervals form a period.

## Considered options

- **Median filter**: rejected; removes legitimate peaks.
- **Moving average**: rejected; cannot follow a trend.
- **IQR**: rejected; assumes a distribution the prices do not have.
- **RANSAC**: rejected; more than one-dimensional data needs.
- **Flex-based stable context**: rejected; changing or relaxing flex silently changed which spikes were smoothed.
- **Direction-aware smoothing for the service actions too**: not decided here; their window search ranks by price
  rather than testing a threshold.
