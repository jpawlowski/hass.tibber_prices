---
comments: false
---

# Removing the integration

Removing the integration takes three steps: delete the entry of each Tibber home, clean up what still refers to the integration, then delete the integration's files.

:::tip Only want to pause it?
Disable the home's entry instead: in the entry's ⋮ menu, select **Disable**. The integration then stops fetching and drops the prices it stored, and fetches fresh ones when you enable the entry again.
:::

## Delete each Tibber home

Each Tibber home you added is its own entry. Repeat these steps for every home:

1. Go to **Settings** > **Devices & services** and select **Tibber Prices & Planning**.
2. Next to the home, open the ⋮ menu and select **Delete**.
3. Confirm.

Deleting a home's entry also removes:

- The home's device and all its entities.
- The home's [time-travel views](time-travel.md), with their devices and entities.
- The repair issues about this home, such as missing tomorrow prices, rate limiting or an outage of the Tibber API.
- The price data the integration stored for the home and for each of its views.

A notice about an earlier update, such as renamed entities, is not tied to the home and can stay under **Settings** > **Repairs**. Open it and confirm it to remove it.

## Clean up what refers to the integration

Home Assistant does not change your own configuration when you delete the integration. Check these places yourself:

- **Dashboards.** The integration loads its [dashboard cards](dashboard-cards.md) into Home Assistant on its own, so there is no dashboard resource to remove. After the integration is gone and Home Assistant has restarted, a card of this integration that is still on a dashboard shows an error. Remove those cards, and any other cards or views that show the integration's entities, such as ones you built from the [dashboard examples](dashboard-examples.md) or [chart examples](chart-examples.md).
- **Automations, scripts and templates.** Anything that uses the integration's entities or calls one of its `tibber_prices.*` [actions](actions.md) stops working. Edit or delete them under **Settings** > **Automations & scenes**, and remove template sensors that read from them.
- **`configuration.yaml`.** If you added a `tibber_prices:` block, for example with `chart_export`, delete it. As long as it is there, Home Assistant keeps loading the integration, even with no home left. Also delete the `custom_components.tibber_prices` lines under `logger:` if you added them for [debug logging](troubleshooting.md#debug-logging).

Restart Home Assistant after editing `configuration.yaml`.

## Delete the integration's files

Remove the files the same way you [installed](installation.md) them:

- **Marketplace or HACS:** Go to **Settings** > **Marketplace** (or open HACS on Home Assistant before 2026.11), open **Tibber Prices & Planning** and remove it from there.
- **Manual installation:** Delete the folder `custom_components/tibber_prices` from your Home Assistant configuration directory.

Then restart Home Assistant.
