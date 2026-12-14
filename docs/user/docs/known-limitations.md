---
comments: false
---

# Known limitations

These limits come from Tibber, from Home Assistant, or from how the integration is built. Each one links to the page that explains it in more detail.

## Tomorrow's prices arrive in the afternoon

Tibber publishes tomorrow's prices around 13:00, and the integration cannot get them any earlier. Until then, the sensors for tomorrow have no value, and timing sensors of best and peak price periods can show "Unknown" when no further period is known yet. If tomorrow's prices are still missing at 18:00, a repair issue tells you. See [Why don't I see tomorrow's prices yet?](faq.md#why-dont-i-see-tomorrows-prices-yet) and [Tomorrow's prices not available](troubleshooting.md#tomorrows-prices-not-available).

## Updates follow a 15-minute cycle

The integration checks for new data every 15 minutes, and the sensors change at each quarter hour. Tibber does not push new prices, so a change can take up to one cycle to show. See [How often does the integration update data?](faq.md#how-often-does-the-integration-update-data)

## The Tibber API limits how often you can ask

Tibber limits the number of requests per API token. If other integrations use the same token, you can reach that limit, and the integration retries later. After three rate-limit errors in a row, a repair issue tells you. Each [time-travel view](time-travel.md#limits) makes requests of its own. See [Sensors show "Unavailable"](troubleshooting.md#sensors-show-unavailable).

## Prices only

The integration reads electricity prices and the details of your home. It does not read your consumption or live readings from a Tibber Pulse. The **Realtime Consumption Enabled** (`realtime_consumption_enabled`) sensor only shows whether real-time consumption is turned on for your home. You need a Tibber electricity contract and an API token; see [Does this work without a Tibber subscription?](faq.md#does-this-work-without-a-tibber-subscription)

## One entry per Tibber home

Each Tibber home is added separately and gets its own entry, its own device and its own entities. With more than one home, actions need the `entry_id` of the home they should use. See [Adding additional homes](configuration.md#adding-additional-homes) and [Actions](actions.md).

## No prices before or after your contract

Right after you sign up, Tibber sends no prices until the switch from your old supplier is confirmed, so only the diagnostic entities exist. When a contract ends, the entities keep showing its last day. See [Contract has not started yet (or has ended)](troubleshooting.md#contract-has-not-started-yet-or-has-ended).

## The currency comes from your Tibber account

The currency of a home is set by Tibber and cannot be changed. You can only choose whether prices show in the base currency (€, kr) or the subunit (ct, øre). See [Currency display](config-currency.md).

## Times follow the home, Home Assistant's own views do not

Tibber's prices belong to the place of the home, so the integration cuts days and shows times in the home's time zone (`home_time_zone`), whatever time zone Home Assistant or your browser uses. The dashboard cards of the integration show them that way; their `time_zone` option can show the times on another clock, while the days stay the home's (see [Days and clock times](dashboard-cards.md#days-and-clock-times)). Home Assistant's own views, such as timestamp sensors, history graphs and the entity dialog, convert times to the time zone your user profile chooses, and time triggers in automations run in Home Assistant's time zone. If your home is in another time zone than Home Assistant, for example a holiday home abroad, the same moment can show different clock times there.

The ApexCharts card from `tibber_prices.get_apexcharts_yaml` belongs to these views too. It shows its axis and tooltips in the time zone your user profile chooses (Home Assistant's with **Server**, the device's with **Local**), and its day charts (`span: day`) start at midnight in that zone, not at the home's midnight. If that zone is behind the home's, the chart for today shows the evening before and only the first hours of the home's day; the prices themselves stay right. When the profile's time zone has the home's offset, the chart matches the home's days. The integration's own chart card always cuts the home's days (see [Days and clock times](dashboard-cards.md#days-and-clock-times)).

## Time-travel views start in October 2025

Tibber switched to quarter-hourly prices on 1 October 2025, and the integration cannot use the older hourly data, so a time-travel view cannot look further back. How much history Tibber still serves is up to Tibber. See [Time-travel views: limits](time-travel.md#limits).

## Home Assistant 2026.12 or newer

The integration needs Home Assistant 2026.12.0 or newer. See [Installation](installation.md#prerequisites).
