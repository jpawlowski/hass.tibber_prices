---
id: 20261229-period-outlier-neighbors-only
status: accepted
supersedes: 20261206-period-outlier-smoothing-direction
rule: .agents/instructions/tibber.periods.instructions.md
---

# An outlier is judged by its neighbors only, and replaced by their mean

## Context

Smoothing exists so that a single interval does not cut a period in two. The zigzag check measured the volatility of
five intervals with the candidate among them, so from about 12.5 % on every spike counted as "volatile" and rejected
itself. The last six intervals of the data skipped the check, which hid the fault there and smoothed ramps and
clusters instead. The predicted price left out the position of the mean and missed a plain ramp by almost four steps.

## Decision

`filter_price_outliers()` looks at three intervals on each side and never at the candidate itself:

- The expected price is their mean. A linear regression over symmetric neighbors predicts exactly that in the middle.
- The candidate lies outside an adaptive confidence band (`CONFIDENCE_LEVEL_MIN` … `CONFIDENCE_LEVEL_MAX`, from the
  day's CV) around it, and by at least `MIN_SPIKE_DEVIATION`.
- The neighbors are stable: `CONTEXT_STABILITY_RATIO` (15 %, never flex), `SYMMETRY_THRESHOLD` against shifts, and a
  standard deviation of at most `VOLATILITY_THRESHOLD` (5 %) of their mean against zigzag.
- No neighbor is closer to the candidate than to the expected price. That rejects clusters of any size, which the 5 %
  alone let through up to about 13 %.

The end of the data has no exception. Unchanged: `reverse_sort` smooths only dips for peak price and only spikes for
best price, `None` both for the service actions; daily extremes stay; statistics use `_original_price`.

## Consequences

One quarter hour of any size up to the daily extreme can now lie inside a period. `price_max`, `price_mean` and
`period_interval_smoothed_count` show it; the CV quality gate does not remove a period found without relaxation. The
symmetry check scales with the noise of the neighbors, so a spike on a steady slope stays unsmoothed.

## Considered options

- **Keep counting direction changes, without the candidate**: rejected; plain noise has too many in 42 % of all cases.
- **Keep comparing the inner neighbors with all neighbors**: rejected; the ratio cannot exceed 1.23, the limit was 2.
- **Median filter, moving average over the candidate, IQR, RANSAC, a flex-based stable context**: rejected as before,
  see the superseded records.
