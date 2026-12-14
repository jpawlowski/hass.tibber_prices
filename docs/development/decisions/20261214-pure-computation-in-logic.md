---
id: 20261214-pure-computation-in-logic
status: accepted
---

# Pure computation lives in `logic/`, and entities may call it

## Context

The blueprint template gained a `logic/` package for data model and computation that imports neither Home Assistant nor
the rest of the integration, checked by `script/architecture-check`. Here that computation sat in `utils/`
(`price.py`, `average.py`, `trend.py`, `price_window.py`, `subscription.py`), in `coordinator/period_handlers/` and in
`service_actions/charging/`, mixed with helpers that read the coordinator data or the home timezone.

## Decision

Move the computation that needs neither into `logic/`: `period_handlers/`, `charging/`, `price/`, `stats.py`,
`trend.py`, `price_window.py`, `subscription.py`, with the constants it needs in `logic/const.py` (`const.py`
re-exports them) and the clock methods it may call as the `TimeSource` protocol in `logic/time.py`. What reads
`coordinator_data` or `dt_util` stays in `utils/`.

Entities may call the pure functions of `logic/` directly, which deviates from the template's "entities read the
result through `coordinator.data`". The sensors derive rolling windows, volatility and trend per entity from the
current interval pool state; precomputing every variant in the coordinator would multiply what it stores for no gain.

The period calculation keeps its logger names under `custom_components.tibber_prices.coordinator.period_handlers`,
which users set in `configuration.yaml`; `logic/period_handlers/loggers.py` builds them.

## Consequences

Old module paths are gone without a shim. A new pure function goes into `logic/`; one that needs Home Assistant or the
coordinator data goes into `utils/`. `logic/` is checked by `script/architecture-check`.
