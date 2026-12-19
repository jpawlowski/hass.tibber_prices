---
id: 20261219-period-overnight-extreme
status: accepted
supersedes: 20261123-period-day-boundaries
rule: .agents/instructions/tibber.periods.instructions.md
---

# Each interval is judged against its own day; the overnight cross-day check yields to the day's own extreme

## Context

Every day has its own minimum, maximum and mean. A period can run across midnight, and the two days can differ a lot:
day-ahead prices for the whole next day are set at noon, so prices jump at midnight without a change in demand. Judging
every interval against one reference either lends a cheap day's threshold to an expensive one or the other way round.

The overnight check, which asks an interval before 06:00 to pass the previous day's flex test as well, blocked the
whole night of 2026-12-20: the day was 6 ct dearer than the one before, its minimum (01:45) lay in the night, and no
night interval passed against the cheaper previous day. The best price period started at 06:00 and ended on the rise
at 07:30, at a relaxation of 42 %.

## Decision

- `build_periods()` judges each interval against the reference prices of the day it belongs to (`ref_date = date_key`).
- Intervals before `CROSS_DAY_OVERNIGHT_VALIDATION_HOUR` (06:00) must also pass the previous day's flex test, for best
  and peak price, **unless the night's best price lies within `OVERNIGHT_EXTREME_REACH` (10 %) of the day's span of
  its reference price** (the minimum for best price, the maximum for peak price). Then the night is the day's own
  valley or peak, not a shift against the neighbour.
- A tomorrow-early peak period that holds tomorrow's highest price is never dropped as superseded by today's late
  peak; a morning peak that is the day's maximum is no artifact.
- `extend_periods_across_midnight()` merges two periods split by midnight only when both sides have a qualifying
  period, the gap is at most `CROSS_DAY_MAX_BRIDGE_GAP_INTERVALS` (one hour) and the merged CV stays within
  `PERIOD_MAX_CV`.
- The per-period attributes `day_volatility_percent`, `day_price_min`, `day_price_max` and `day_price_span` let users
  judge how much a classification change at midnight matters.

## Consequences

A period may break at midnight when the days differ, and that is the correct result. On a day whose extreme is in the
night, the night is no longer protected against the previous day's reference, so a night interval can qualify that the
previous day's level would have rejected: the intended outcome there, since the day's own extreme belongs in a period.

## Considered options

- **Exempting only intervals within a tolerance of the daily extreme**: rejected; the night of 2026-12-20 varies by
  1 ct around its minimum, so the exempt intervals are too few to form a period.
- **Exempting only a day whose extreme falls before 06:00**: rejected; a minimum at 06:00 instead of 01:45 brings the
  same blocked night back.
- **Dropping the overnight check**: rejected; it still keeps a night that is cheap only against a dearer neighbour out
  of the periods on days whose extreme lies elsewhere.
- **The period start day's reference for the whole period**, **adjusting flex at midnight**, **always splitting at
  midnight**, **the next day's reference after midnight**: rejected as in the superseded record.
