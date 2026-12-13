# Chart & Visualization Actions

Actions for generating chart data and ApexCharts configurations from your Tibber price data.

:::tip Entity ID tip
`<home_name>` is a placeholder for your Tibber home display name in Home Assistant. Entity IDs are derived from the displayed name (localized), so the exact slug may differ. **Can't find a sensor?** Use the **[Entity Reference (All Languages)](sensor-reference.md)** to search by name in your language.
:::

---

## tibber_prices.get_chartdata

**Purpose:** Returns electricity price data in chart-friendly formats for visualization and analysis.

**Key Features:**

-   **Flexible Output Formats**: Array of objects or array of arrays
-   **Time Range Selection**: Filter by day (yesterday, today, tomorrow)
-   **Price Filtering**: Filter by price level or rating
-   **Period Support**: Return best/peak price period summaries instead of intervals
-   **Resolution Control**: Interval (15-minute) or hourly averages per clock hour (:00–:59)
-   **Customizable Field Names**: Rename output fields to match your chart library
-   **Currency Control**: Override integration default - use base (€/kWh, kr/kWh) or subunit (ct/kWh, øre/kWh)

**Basic Example:**

<details>
<summary>Show YAML: Chart Data Action</summary>

```yaml
service: tibber_prices.get_chartdata
data:
    entry_id: YOUR_CONFIG_ENTRY_ID
    day: ["today", "tomorrow"]
    output_format: array_of_objects
response_variable: chart_data
```

</details>

**Response Format:**

<details>
<summary>Show JSON: Chart Data Response</summary>

```json
{
    "data": [
        {
            "start_time": "2025-11-17T00:00:00+01:00",
            "price_per_kwh": 0.2534
        },
        {
            "start_time": "2025-11-17T00:15:00+01:00",
            "price_per_kwh": 0.2498
        }
    ]
}
```

</details>

**Common Parameters:**

| Parameter        | Description                                 | Default                 |
| ---------------- | ------------------------------------------- | ----------------------- |
| `entry_id`       | Config entry ID (optional — auto-selects if only one home) | Auto |
| `day`            | Days to include: yesterday, today, tomorrow | `["today", "tomorrow"]` |
| `output_format`  | `array_of_objects` or `array_of_arrays`     | `array_of_objects`      |
| `resolution`     | `interval` (15-min) or `hourly` (clock hour) | `interval`              |
| `price_source`   | Primary price series: `total`, `energy`, or `tax` | `total`           |
| `subunit_currency` | Override display mode: `true` for subunit (ct/øre), `false` for base (€/kr) | Integration setting |
| `round_decimals` | Decimal places (0-10)                       | 2 (subunit) or 4 (base) |

**Rolling Window Mode:**

Omit the `day` parameter to get a dynamic 48-hour rolling window that automatically adapts to data availability:

<details>
<summary>Show YAML: Rolling Window Mode</summary>

```yaml
service: tibber_prices.get_chartdata
data:
    entry_id: YOUR_CONFIG_ENTRY_ID
    # Omit 'day' for rolling window
    output_format: array_of_objects
response_variable: chart_data
```

</details>

**Behavior:**
-   **When tomorrow's prices are complete** (every quarter hour of tomorrow, typically after ~13:00): Returns today + tomorrow
-   **Until then** (none or only part of tomorrow is there): Returns yesterday + today. Ask for `day: tomorrow` to get the part that is there

This is useful for charts that should always show a 48-hour window without manual day selection.

**Period Filter Example:**

Get best price periods as summaries instead of intervals:

<details>
<summary>Show YAML: Period Filter</summary>

```yaml
service: tibber_prices.get_chartdata
data:
    entry_id: YOUR_CONFIG_ENTRY_ID
    period_filter: best_price # or peak_price
    day: ["today", "tomorrow"]
    include_level: true
    include_rating_level: true
response_variable: periods
```

</details>

**Advanced Filtering:**

<details>
<summary>Show YAML: Advanced Filtering</summary>

```yaml
service: tibber_prices.get_chartdata
data:
    entry_id: YOUR_CONFIG_ENTRY_ID
    level_filter: ["VERY_CHEAP", "CHEAP"] # Only cheap periods
    rating_level_filter: ["LOW"] # Only low-rated prices
    insert_nulls: segments # Add nulls at segment boundaries
```

</details>

**Complete Documentation:**

For detailed parameter descriptions, open **Developer Tools → Actions** and select `tibber_prices.get_chartdata`. The inline documentation is stored in `services.yaml` because actions are backed by services.

### Price Source (`price_source`)

By default, charts use the **total** price (energy + taxes + fees) as the main price series. With `price_source` you can switch the **primary** value to a single component instead:

| Value | Main price series |
|-------|-------------------|
| `total` (default) | Full price including energy, taxes, and fees |
| `energy` | Raw spot/energy price only (excluding taxes and fees) |
| `tax` | Tax and fee component only |

<details>
<summary>Show YAML: Chart based on the raw energy price</summary>

```yaml
service: tibber_prices.get_chartdata
data:
    entry_id: YOUR_CONFIG_ENTRY_ID
    day: ["today", "tomorrow"]
    price_source: energy # main price = spot price only
response_variable: chart_data
```

</details>

:::tip `price_source` vs. `include_energy` / `include_tax`
These solve different problems:

- **`price_source`** changes *which* component becomes the **main** price value (one series).
- **`include_energy` / `include_tax`** (see below) keep the total price as main value but **add extra fields** so you can show energy and tax **alongside** the total in the same chart.
:::

This parameter also applies to [`get_apexcharts_yaml`](#tibber_pricesget_apexcharts_yaml).

### Energy & Tax Fields

You can include the raw energy price (spot price) and/or tax component in chart data output. This is useful for visualizing how the total price is composed over time, or for feed-in calculations.

| Parameter | Description | Default |
|-----------|-------------|---------|
| `include_energy` | Include raw energy/spot price per data point | `false` |
| `include_tax` | Include tax/fees component per data point | `false` |
| `energy_field` | Custom field name for energy price | `energy_price` |
| `tax_field` | Custom field name for tax | `tax` |

**Example: Chart with price composition**

<details>
<summary>Show YAML: Energy and Tax Fields</summary>

```yaml
service: tibber_prices.get_chartdata
data:
    entry_id: YOUR_CONFIG_ENTRY_ID
    day: ["today", "tomorrow"]
    include_energy: true
    include_tax: true
response_variable: chart_data
```

</details>

Returns data points like:

<details>
<summary>Show JSON: Returns data points like</summary>

```json
{
    "start_time": "2025-11-17T14:00:00+01:00",
    "price_per_kwh": 25.34,
    "energy_price": 12.18,
    "tax": 13.16
}
```

</details>

**Use case — Solar feed-in chart:** Overlay the energy price (what you earn by exporting) alongside the total price to visualize the best export windows. See [Energy & Tax Attributes](sensors-energy-tax.md) for more use cases.

---

## tibber_prices.get_apexcharts_yaml

:::info ApexCharts Card 3.0.0 or later
The generated YAML needs ApexCharts Card 3.0.0 or later; versions 2.5.0 and 2.5.1 draw empty charts. For new dashboards we recommend the integration's own **[Chart Card](dashboard-cards.md#chart-card)** ([why](chart-examples.md)).
:::

**Purpose:** Generates an ApexCharts card for the prices of one home. It is a starting point to adapt: the integration is a data provider, and `get_chartdata` gives you the data for charts of your own.

**Prerequisites:** [ApexCharts Card](https://github.com/RomRider/apexcharts-card) 3.0.0 or later, and nothing else.

**What the card shows:**

- **An area per price level**: VERY_CHEAP to VERY_EXPENSIVE (`level_type: level`), or LOW, NORMAL and HIGH (`rating_level`, the default)
- **The price as a line**, with the current price and the lowest, average and highest price of the period shown in the header, a dashed line at the average, and markers at the lowest and highest price
- **Best and peak price periods** as light bands behind the prices (`highlight_best_price`, `highlight_peak_price`); the peak price band starts hidden, the legend shows it
- **A tooltip** with the price, its level and the period it falls in
- **A line at midnight** in the views over two days
- **Translated labels** in your Home Assistant system language, or the one you pick with `language` (de, en, nb, nl, sv)

**Quick Example:**

<details>
<summary>Show YAML: Quick Example</summary>

```yaml
action: tibber_prices.get_apexcharts_yaml
data:
    entry_id: YOUR_CONFIG_ENTRY_ID
    day: today  # Optional: yesterday, today, tomorrow, rolling_window, rolling_window_autozoom, switchable
    level_type: rating_level  # or "level" for 5-level classification
    resolution: switchable  # Optional: interval, hourly, switchable
    highlight_best_price: true
response_variable: apexcharts_config
```

</details>

Paste the response into a manual card of your dashboard.

**Day options:**

- **Fixed days** (`yesterday`, `today`, `tomorrow`): one day from midnight to midnight
- **Rolling Window** (`rolling_window`, the default): two days, yesterday and today until tomorrow's prices are in, then today and tomorrow
- **Rolling Window (Auto-Zoom)** (`rolling_window_autozoom`): starts two hours before now and ends with the last price there is; the chart shrinks every 15 minutes
- **Switchable** (`switchable`): Outlook (the auto-zoom), Today, Tomorrow and 2 days in one card, with buttons to switch between them. Tomorrow is passed over while its prices aren't in

The rolling views follow `binary_sensor.<home_name>_tomorrow_s_data_available` and the clock in the card itself, so they need no other card.

**Resolution options:** `interval` (the default) draws the 15-minute prices, `hourly` the average per clock hour, and `switchable` adds 15 min and 60 min buttons to the card. A card has one row of buttons, so `day: switchable` and `resolution: switchable` can't be combined.

**Y-axis scaling:** the views over more than one day take the range of the price axis from the `chart_metadata` sensor. While the sensor is disabled, ApexCharts scales the axis itself, and once you enable it the card uses it without generating the YAML again.

**Level Type Options:**

- **`rating_level`** (default): 3 series (LOW, NORMAL, HIGH) - based on your personal thresholds
- **`level`**: 5 series (VERY_CHEAP, CHEAP, NORMAL, EXPENSIVE, VERY_EXPENSIVE) - absolute price ranges

**Price Source Option:**

Like `get_chartdata`, this action accepts a `price_source` parameter (`total`, `energy`, or `tax`) to choose which price component the generated chart plots. Defaults to `total`. See [Price Source](#price-source-price_source) above for details.

**Documentation:** Refer to **Developer Tools → Actions** for descriptions of the fields exposed by this action.

---

## Migration from Chart Data Export Sensor

If you're still using the `sensor.<home_name>_chart_data_export` sensor, consider migrating to the `tibber_prices.get_chartdata` action:

**Benefits:**

-   No HA restart required for configuration changes
-   More flexible filtering and formatting options
-   Better performance (on-demand instead of polling)
-   Future-proof (active development)

**Migration Steps:**

1. Note your current sensor configuration (the `chart_export` block in `configuration.yaml`, which is deprecated)
2. Create automation/script that calls `tibber_prices.get_chartdata` with the same parameters
3. Test the new approach
4. Disable the old sensor when satisfied
