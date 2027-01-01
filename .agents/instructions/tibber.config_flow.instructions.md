---
name: "Tibber Config Flow"
description: "Which schema and validator module in config_flow_handler/ a field or check belongs in"
applyTo: "custom_components/tibber_prices/config_flow_handler/**"
paths:
  - "custom_components/tibber_prices/config_flow_handler/**"
---

# Tibber Config Flow Instructions

**Procedure:** `haci-config-flow` (plugin `haci-build`). This file adds this integration's own rules to
`haci.config-flow` and `blueprint.config_flow`.

- **A period, rating, volatility or trend option goes into its step's module in `schemas/`** (`periods.py`,
  `price_classification.py`, `price_trend.py`), not into `schemas/options.py`, which holds only the general, display,
  chart data export and reset steps.
- **The best price and peak price steps share one builder** in `schemas/periods.py`: a new period option is a field of
  `_TibberPricesPeriodStep`, set in both `_BEST_PRICE` and `_PEAK_PRICE`.
- **A slider comes from `slider()`** in `schemas/selectors.py`.
- **Range checks** go into `validators/periods.py` (period options) or `validators/thresholds.py` (rating, volatility
  and trend thresholds); `validators/credentials.py` only talks to Tibber.
- Callers import from the `schemas` and `validators` packages, so export a new function in their `__init__.py`.
- **Text a flow puts into a dialog itself (placeholders, labels of options) uses `async_load_dialog_language()`**
  (`language.py`), the language of the person who sees it. `hass.config.language` is only for what is stored, such as
  titles.
