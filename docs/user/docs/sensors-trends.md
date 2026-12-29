# Trend Sensors

:::tip Entity ID tip
`<home_name>` is a placeholder for your Tibber home display name in Home Assistant. Entity IDs are derived from the displayed name (localized), so the exact slug may differ. **Can't find a sensor?** Use the **[Entity Reference (All Languages)](sensor-reference.md)** to search by name in your language.
:::

Trend sensors help you understand **whether to act now or wait**. The integration provides these families:

- **Price Outlook Sensors (1h–12h):** Compare current price vs. future window average — "Is now cheaper than the next Nh on average?"
- **Price Trajectory Sensors (2h–12h):** Compare first half vs. second half of the window — "Are prices rising or falling *within* the window?"
- **[Current Price Trend](#current-price-trend)** with **Next Price Trend Change:** The direction prices are moving in right now, and when it changes — "Are prices going up or down at the moment?"

---

## Price Outlook Sensors (1h–12h)

These sensors compare the **current price** with the **average price** of the next N hours:

| Sensor | Compares Against |
|--------|-----------------|
| **Price Outlook (1h)** (`price_outlook_1h`) | Average of next 1 hour |
| **Price Outlook (2h)** (`price_outlook_2h`) | Average of next 2 hours |
| **Price Outlook (3h)** (`price_outlook_3h`) | Average of next 3 hours |
| **Price Outlook (4h)** (`price_outlook_4h`) | Average of next 4 hours |
| **Price Outlook (5h)** (`price_outlook_5h`) | Average of next 5 hours |
| **Price Outlook (6h)** (`price_outlook_6h`) | Average of next 6 hours |
| **Price Outlook (8h)** (`price_outlook_8h`) | Average of next 8 hours |
| **Price Outlook (12h)** (`price_outlook_12h`) | Average of next 12 hours |

:::info Same Starting Point — All Outlook Sensors Use Your Current Price
All outlook sensors share the **same base: your current 15-minute price**. They differ only in how far ahead they average. The windows **overlap** — the 3h average includes ALL intervals from the 1h and 2h windows, plus one more hour.

**This means:**
- `price_outlook_3h` shows "current price vs. average of the **entire** next 3 hours" — **not** "what happens between hour 2 and hour 3"
- If 1h shows `falling` but 6h shows `rising`: near-term prices are below your current price, but looking at the full 6h window (which includes expensive evening hours), the overall average is above your current price
- Larger windows smooth out short-term fluctuations — a 30-minute price spike affects the 1h average more than the 6h average

**⚠️ `falling` says that cheaper prices are ahead, not when.** The window average is below your current price, so waiting pays off on average. At the lowest price of the window itself, an outlook sensor shows `rising` or `stable`, never `falling`. Use `price_trajectory_3h` to see which half of the window is cheaper.
:::

**States:** Each sensor has one of five states:

```mermaid
stateDiagram-v2
    direction LR

    SF: ⬇️⬇️ strongly_falling<br/><small>−2 · future ≤ −9%</small>
    F: ⬇️ falling<br/><small>−1 · future ≤ −3%</small>
    S: ➡️ stable<br/><small>0 · within ±3%</small>
    R: ⬆️ rising<br/><small>+1 · future ≥ +3%</small>
    SR: ⬆️⬆️ strongly_rising<br/><small>+2 · future ≥ +9%</small>

    SF --> F: price recovers
    F --> S: approaches average
    S --> R: future rises
    R --> SR: accelerates
    SR --> R: slows down
    R --> S: stabilizes
    S --> F: future drops
    F --> SF: accelerates
```

| State | Meaning | `trend_value` |
|-------|---------|---------------|
| `strongly_falling` | The average ahead is much lower than the current price | -2 |
| `falling` | The average ahead is lower than the current price | -1 |
| `stable` | The average ahead is close to the current price | 0 |
| `rising` | The average ahead is higher than the current price | +1 |
| `strongly_rising` | The average ahead is much higher than the current price | +2 |

**Key attributes:**

| Attribute | Description | Example |
|-----------|-------------|---------|
| `trend_value` | Numeric value for automations (-2 to +2) | `-1` |
| `trend_Nh_percent` | Percentage difference from current price | `-12.3` |
| `next_Nh_avg` | Average price in the future window | `18.5` |
| `second_half_Nh_avg` | Average price in later half of window | `16.2` |
| `threshold_rising_percent` | Active rising threshold after volatility adjustment | `3.0` |
| `threshold_rising_strongly_percent` | Active strongly-rising threshold after volatility adjustment | `4.8` |
| `threshold_falling_percent` | Active falling threshold after volatility adjustment | `-3.0` |
| `threshold_falling_strongly_percent` | Active strongly-falling threshold after volatility adjustment | `-4.8` |
| `volatility_factor` | Applied multiplier (0.6 = low, 1.0 = moderate, 1.4 = high volatility) | `0.8` |

**Tip:** The `trend_value` attribute (`-2` to `+2`) is ideal for automations — use numeric comparisons instead of matching translated state strings.

---

## Price Trajectory Sensors (2h–12h)

These sensors compare the **first half** of the future window against the **second half** — revealing the price *direction within* the window.

| Sensor | Compares |
|--------|----------|
| **Price Trajectory (2h)** (`price_trajectory_2h`) | Avg of hour 1 vs avg of hour 2 |
| **Price Trajectory (3h)** (`price_trajectory_3h`) | Avg of first 1.5h vs avg of second 1.5h |
| **Price Trajectory (4h)** (`price_trajectory_4h`) | Avg of first 2h vs avg of second 2h |
| **Price Trajectory (5h)** (`price_trajectory_5h`) | Avg of first 2.5h vs avg of second 2.5h |
| **Price Trajectory (6h)** (`price_trajectory_6h`) | Avg of first 3h vs avg of second 3h |
| **Price Trajectory (8h)** (`price_trajectory_8h`) | Avg of first 4h vs avg of second 4h |
| **Price Trajectory (12h)** (`price_trajectory_12h`) | Avg of first 6h vs avg of second 6h |

**States:** Same 5-level scale as outlook sensors (`strongly_falling` → `strongly_rising`).

:::info Why trajectory sensors complement outlook sensors
The outlook tells you whether the window is cheaper or more expensive than **now**. The trajectory tells you which **half** of the window is cheaper. Together they narrow down when to start. The strong states (`strongly_falling`, `strongly_rising`) read the same way.

| Combination | What the averages say | What to do |
|-------------|-----------------------|------------|
| Outlook `falling` + Trajectory `rising` | The first half is cheaper than now, and cheaper than the second half | **Wait a little**, but not until the end of the window |
| Outlook `falling` + Trajectory `falling` | The second half is cheaper than now, and cheaper than the first half | **Wait for the second half** if you can |
| Outlook `rising` + Trajectory `rising` | The second half is more expensive than now, and more expensive than the first half | **Start now or soon**, not in the second half |
| Outlook `rising` + Trajectory `falling` | The first half is more expensive than now, and more expensive than the second half | **Start now**, or wait for the second half if it is cheaper than now: `second_half_3h_diff_from_current_percent` is then negative |

These are averages: single quarter hours can be cheaper or more expensive than their half of the window. For the cheapest window itself, use the **Best Price Period** (`best_price_period`).
:::

**Key attributes:**

| Attribute | Description | Example |
|-----------|-------------|---------|
| `trend_value` | Numeric value for automations (-2 to +2) | `1` |
| `first_half_4h_avg` | Average price in first half of the window (hour count in the name) | `12.4` |
| `second_half_4h_avg` | Average price in second half of the window | `18.1` |
| `first_half_4h_diff_from_current_percent` | First half vs current price, in percent | `-3.2` |
| `second_half_4h_diff_from_current_percent` | Second half vs current price, in percent | `46.0` |

---

## Current Price Trend

**Entity ID:** `sensor.<home_name>_current_price_trend`

This sensor shows **in which direction prices are moving right now**. It fits a trend line through the prices from **1.5 hours ago to 1.5 hours ahead** and reads its slope at the current interval.

How it differs from the outlook sensors:

| | Current Price Trend | Price Outlook |
|---|---|---|
| **Question** | "Are prices going up or down right now?" | "Is now cheaper than the coming hours?" |
| **Calculation** | Slope of a trend line centered on now | Current price vs. average of the next N hours |
| **Single outlier interval** | Ignored (robust Theil-Sen line) | Flips the result |
| **At a price minimum** | Turns from falling to rising | Shows `rising`, or `stable` if prices barely change |

The line is centered on now on purpose: a fitted line describes the slope in the middle of its window. A window that started at now would report the direction 1.5 hours later, for example "rising" while prices still fall toward a minimum.

A new direction only counts once it holds for 3 intervals (configurable: 2–6). Because of that, the state, [Next Price Trend Change](#next-price-trend-change) and the attributes below always describe the same timeline.

**States:** Same 5-level scale as the outlook sensors. Thresholds (default ±3 % / ±9 %, volatility-adaptive, with a minimum absolute change) apply to the change along the trend line over 1.5 hours, relative to the average price level.

**Key attributes:**

| Attribute | Description | Example |
|-----------|-------------|---------|
| `previous_direction` | Direction before the current one (`rising`, `stable` or `falling`) | `falling` |
| `price_direction_duration_minutes` | How long the current direction has held | `45` |
| `price_direction_since` | When the current direction started | `2025-11-08T14:00:00+01:00` |

---

## Next Price Trend Change

**Entity ID:** `sensor.<home_name>_next_price_trend_change`

This sensor tells you **when the current trend changes direction next**. It reads the same trend timeline as Current Price Trend: a change needs 3 consecutive intervals (configurable: 2–6) in the new direction and is dated to the first of them, so short-lived price spikes never trigger it.

**Important:** Only **direction changes** count as trend changes. The five states are grouped into three directions:

| Direction | States |
|-----------|--------|
| **falling** | `strongly_falling`, `falling` |
| **stable** | `stable` |
| **rising** | `rising`, `strongly_rising` |

A change from `rising` to `strongly_rising` (same direction) is **not** reported as a trend change — only actual reversals like `rising` → `stable` or `falling` → `rising`.

**State:** Timestamp of the next trend change (or `unknown` if no change is predicted).

**Key attributes:**

| Attribute | Description | Example |
|-----------|-------------|---------|
| `direction` | What the trend will change TO | `rising` |
| `from_direction` | Current trend (will change FROM) | `falling` |
| `minutes_until_change` | Minutes until trend changes | `90` |
| `price_at_change` | Price at the change point | `13.8` |
| `price_avg_after_change` | Average price of the 3 hours after the change | `18.1` |
| `threshold_rising_percent` | Active rising threshold after volatility adjustment | `3.0` |
| `threshold_rising_strongly_percent` | Active strongly-rising threshold after volatility adjustment | `4.8` |
| `threshold_falling_percent` | Active falling threshold after volatility adjustment | `-3.0` |
| `threshold_falling_strongly_percent` | Active strongly-falling threshold after volatility adjustment | `-4.8` |
| `volatility_factor` | Applied multiplier (0.6 = low, 1.0 = moderate, 1.4 = high volatility) | `0.8` |

:::info How the detection works — one trend timeline
For every interval from 24 hours back to the end of the known prices, the integration fits a trend line through 1.5 hours on either side and classifies its direction. Then it groups those directions into a timeline:

1. A new direction starts once **3 consecutive intervals** agree on it (shorter deviations are outliers).
2. **Current Price Trend** is the direction at the current interval.
3. **Next Price Trend Change** is the start of the next direction.
4. `price_direction_since` is the start of the current direction.

Because all three come from the same timeline, the state switches exactly where the change was announced.
:::

:::note Timing on V-shaped price days
The trend line is centered on each interval, so a change lands close to the actual turning point. Example from a V-shaped day (minimum at 13:45):

```
Time    Price    Current Price Trend
13:00   16 ct    strongly_falling
13:15   15 ct    strongly_falling
13:30   14 ct    falling
13:45   13 ct    strongly_rising   ← minimum: the trend turns here
14:00   15 ct    strongly_rising
```

Because the line smooths over 3 hours, the start of a steep move can show up to about 30 minutes early, and the end of one (prices level off) about 30–45 minutes late.

| Goal | Use |
|------|-----|
| "Are prices going up or down right now?" | **Current Price Trend** |
| "When will the direction change?" | **Next Price Trend Change** |
| "Is now cheaper than the next hours?" | **Price Outlook** (`price_outlook_3h`, …) |
| "When is the cheapest window to run my appliance?" | **Best Price Period** (`best_price_period`, `best_price_next_start_time`) |
:::

---

## Next Price Trend Change In (Countdown)

**Entity ID:** `sensor.<home_name>_next_price_trend_change_in`

A **countdown timer** companion to the Next Price Trend Change sensor above. Instead of a timestamp, it shows **how many minutes** remain until the trend changes direction.

**State:** Duration in minutes until the next trend change (displayed in hours via HA unit conversion). The state is `unknown` if no change is predicted.

**Use cases:**
- Dashboard countdown: "Trend changes in 1.5 h"
- Automation trigger: "If trend change is less than 15 minutes away, prepare for price direction change"

**Example automation:**

<details>
<summary>Show YAML: Example automation</summary>

```yaml
trigger:
  - platform: numeric_state
    entity_id: sensor.<home_name>_next_price_trend_change_in
    below: 0.25  # 15 minutes (displayed in hours)
action:
  - service: notify.mobile_app
    data:
      message: "Price trend is about to change direction!"
```

</details>

**Tip:** Use this sensor for "HOW LONG" and the Next Price Trend Change sensor (timestamp) for "WHEN".

---

## How to Use Trend Sensors for Decisions

:::danger Common Misconception — Don't "Wait for Stable"!
This applies to the **outlook sensors**. A natural intuition is to treat their states like a stock ticker:

- ❌ "It's **falling** → I'll wait until it reaches **stable** (the bottom)"
- ❌ "It's **rising** → too late, I missed the best price"
- ❌ "It's **stable** → now is the perfect time to act!"

**This is wrong.** Outlook sensors don't show a direction — they show a **comparison** between your current price and future prices. The correct interpretation is the opposite (for the direction itself, use [Current Price Trend](#current-price-trend)):

| State | What the Sensor Calculates | ✅ Correct Action |
|-------|---------------------------|-------------------|
| `falling` | Current price **higher** than future average | **WAIT** — cheaper prices are coming |
| `strongly_falling` | Current price **much higher** than future average | **DEFINITELY WAIT** — significant savings ahead |
| `stable` | Current price **≈ equal** to future average | **Timing doesn't matter** — start whenever convenient |
| `rising` | Current price **lower** than future average | **ACT NOW** — waiting costs more on average |
| `strongly_rising` | Current price **much lower** than future average | **ACT IMMEDIATELY** — waiting costs much more on average |

**"Rising" is NOT "too late" — it means NOW is a good time, because the average price ahead is higher.** Single quarter hours can still be cheaper than now.
:::

### Basic Automation Pattern

For most appliances (dishwasher, washing machine, dryer), a single outlook sensor is enough:

<details>
<summary>Show YAML: Basic Automation Pattern</summary>

```yaml
# Example: Start dishwasher when prices are favorable
trigger:
  - platform: state
    entity_id: sensor.my_home_price_outlook_3h
condition:
  - condition: numeric_state
    entity_id: sensor.my_home_price_outlook_3h
    attribute: trend_value
    # rising (1) or strongly_rising (2) = act now
    above: 0
action:
  - service: switch.turn_on
    target:
      entity_id: switch.dishwasher
```

</details>

### Combining Multiple Windows

When short-term and long-term trends disagree, you get richer insight:

| 1h Outlook | 6h Outlook | Interpretation | Recommendation |
|----------|----------|---------------|----------------|
| `rising` | `rising` | Now is cheaper than the average of both windows | **Start now** |
| `falling` | `falling` | Now is more expensive than the average of both windows | **Wait** |
| `falling` | `rising` | Brief dip, then expensive evening | **Wait briefly**, then start during the dip |
| `rising` | `falling` | Short spike, but cheaper hours ahead | **Wait** if you can — better prices coming |
| `stable` | any | Short-term doesn't matter | Use the **longer window** for your decision |

### Dashboard Quick-Glance

On your dashboard, trend sensors give an instant overview:

- 🟢 All **falling/strongly_falling** → "Relax, it gets cheaper on average — wait"
- 🔴 All **rising/strongly_rising** → "Start what you can — it gets more expensive on average"
- 🟡 **Mixed** → Compare short-term vs. long-term sensors, or check the Best Price Period sensor

---

## Outlook & Trajectory vs Average Sensors

Both sensor families provide future price information, but serve different purposes:

| | Outlook/Trajectory Sensors | Average Sensors |
|--|---------------------------|-----------------|
| **Purpose** | Dashboard display, quick visual overview | Automations, precise numeric comparisons |
| **Output** | Classification (falling/stable/rising) | Exact price values (ct/kWh) |
| **Best for** | "Should I worry about prices?" | "Is the future average below 15 ct?" |
| **Use in** | Dashboard icons, status displays | Template conditions, numeric thresholds |

**Design principle:** Use **trend sensors** (enum) for visual feedback at a glance, use **average sensors** (numeric) for precise decision-making in automations.

## Configuration

Trend thresholds can be adjusted in the options flow:

1. Go to **Settings → Devices & Services → Tibber Prices**
2. Click **Configure** on your home
3. Navigate to **📈 Price Trend Thresholds**
4. Adjust the rising/falling and strongly rising/falling percentages

The thresholds are **volatility-adaptive**: on days with high price volatility, thresholds are widened automatically to prevent constant state changes. This means the trend sensors give more stable readings during volatile market conditions.
