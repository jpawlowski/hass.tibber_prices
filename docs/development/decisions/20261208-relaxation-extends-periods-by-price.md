---
id: 20261208-relaxation-extends-periods-by-price
status: accepted
rule: .agents/instructions/tibber.periods.instructions.md
---

# A relaxed candidate extends an existing period only by intervals close to its mean

## Context

Relaxation finds candidates at a higher flex. One that overlapped an existing period was merged whole if the overlap
was partial and dropped if it contained the period, so a period grew or not depending on how the candidates happened
to be cut (#368). The merged period then took the newer candidate's relaxation attributes: a period found almost
entirely at the configured flex read as found at 50 % (#367).

## Decision

- A candidate that overlaps, touches or contains an existing period never replaces it. The period grows outward into
  the candidate only while the next interval lies within `RELAXED_EXTENSION_REACH` (two relaxation steps of flex, on
  the interval's own day) of the period's mean; the rest of the candidate is dropped.
- The extension stops one interval short of a neighbouring period and never joins two periods: relaxation runs to find
  more periods, not fewer.
- A merged period takes the relaxation attributes of the part with more intervals, in both merge paths.

Measured on 35 recorded days (70 results): 22 change, 17 grow by mostly one or two quarter hours, 5 return to their
baseline span with correct attributes; a price plateau beside a period now joins it.

## Consequences

Relaxation results no longer depend on how candidates are cut, and `relaxation_active` describes most of a period.
Accepted: a candidate's part beyond a price step is lost even where it would have qualified as a period of its own.

## Considered options

- **Merging a containing candidate under the CV gate**: rejected; it changed 46 of 60 results, almost all by widening,
  because each flex step's candidate contains the baseline period.
- **Relaxed candidates never change an existing period**: rejected; a plateau next to a period never joins it.
- **One relaxation step as the reach, or one step beyond the period's weakest interval, or a share of the price**:
  rejected; the first misses plateau noise, the others widen 34 to 40 results.
