---
sidebar_label: 📈 Price Trend
---

# 📈 Price Trend Thresholds

**Settings → Devices & Services → Tibber Prices → Configure → 📈 Price Trend**

---

The Price Outlook sensors report whether the average price of the coming hours is above, below, or close to the current price. These thresholds define how large the difference must be before a sensor leaves `stable`. The Price Trajectory and Current Price Trend sensors use the same thresholds for their own comparisons.

See **[Trend Sensors](sensors-trends.md)** for a full explanation of all trend sensors, how volatility-adaption works, and automation examples.

## Settings

| Setting | Default | Description |
|---------|---------|-------------|
| **Rising** | +3% | Future average this much above current → `rising` |
| **Strongly rising** | +9% | Future average far above current → `strongly_rising` |
| **Falling** | -3% | Future average this much below current → `falling` |
| **Strongly falling** | -9% | Future average far below current → `strongly_falling` |

A difference between the falling and rising thresholds is reported as `stable`.

## Volatility-adaptive thresholds

The thresholds adapt to how much prices vary in the hours a sensor looks at. They widen when prices swing a lot, so the sensor doesn't flicker, and narrow when prices are calm, so it still notices small changes. The [volatility levels](config-volatility.md) decide the scaling:

- **Low volatility**: Thresholds multiplied by 0.6 (more sensitive)
- **Moderate volatility**: Thresholds used as they are
- **High / Very High volatility**: Thresholds multiplied by 1.4 (less sensitive)

This means the same `rising` threshold (3%) takes effect at 1.8% when prices are calm and at 4.2% when they swing a lot. The scaling is automatic — you only need to configure the baseline values here.

## Adjusting for your market

- If trend sensors flicker too often on typical days → increase all thresholds slightly (e.g., 4% / 12%)
- If trend sensors rarely change even on obviously moving price days → decrease thresholds (e.g., 2% / 6%)
- For markets with structural day/night patterns, consider using the `strongly_*` states in automations to ensure only major movements trigger actions
