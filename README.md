<!-- ha-marketplace:exclude-start -->

# Tibber Prices & Planning

<div align="center">
  <img src="https://raw.githubusercontent.com/jpawlowski/hass.tibber_prices/main/images/header.svg" alt="Tibber Prices & Planning" width="600">
</div>

<!-- ha-marketplace:exclude-end -->

<!-- blueprint-origin:start -->
<!-- Optional: move or delete this block. If you keep the seals, leave them unchanged; the sentence is yours.
     The release notes get them from .github/release-notes/footer.md. -->
<a href="https://github.com/jpawlowski/ha-integration-blueprint/blob/main/docs/blueprint/BUILT_ON.md#cared-for">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/jpawlowski/ha-integration-blueprint/main/docs/blueprint/assets/cared-for-dark.svg">
    <img src="https://raw.githubusercontent.com/jpawlowski/ha-integration-blueprint/main/docs/blueprint/assets/cared-for-light.svg" alt="Cared for by a person" width="120" height="120" align="right">
  </picture>
</a>
<a href="https://github.com/jpawlowski/ha-integration-blueprint/blob/main/docs/blueprint/BUILT_ON.md#built-to-last">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/jpawlowski/ha-integration-blueprint/main/docs/blueprint/assets/built-to-last-dark.svg">
    <img src="https://raw.githubusercontent.com/jpawlowski/ha-integration-blueprint/main/docs/blueprint/assets/built-to-last-light.svg" alt="Built to last, HA Blueprint" width="120" height="120" align="right">
  </picture>
</a>

AI tools help build this. Deciding what goes in and keeping it working still takes a person's time.

<!-- blueprint-origin:end -->

<!-- ha-marketplace:exclude-start -->

[![GitHub Release][releases-shield]][releases]
[![GitHub Activity][commits-shield]][commits]
[![License][license-shield]](LICENSE)

[![Project Maintenance][maintenance-shield]][user_profile]
[![Checks][checks-shield]][checks]

<a href="https://www.buymeacoffee.com/jpawlowski" target="_blank"><img src="https://raw.githubusercontent.com/jpawlowski/hass.tibber_prices/main/images/bmc-button.svg" alt="Buy Me A Coffee" height="41" width="174"></a>

<!-- ha-marketplace:exclude-end -->

<!-- ha-marketplace:exclude-start -->

**✨ Develop in the cloud:** Want to contribute or customize this integration? Open it directly in GitHub Codespaces - no local setup required!

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/jpawlowski/hass.tibber_prices?quickstart=1)

<!-- ha-marketplace:exclude-end -->

> **⚠️ Not affiliated with Tibber**
> This is an independent, community-maintained integration for Home Assistant. It is **not** an official Tibber product and is **not** affiliated with or endorsed by Tibber AS.

<!-- ha-marketplace:exclude-start -->

**Plan your electricity use around Tibber's quarter-hourly prices.** 100+ sensors with price levels and ratings, best and peak price periods, forecasts, trends and volatility, plus scheduling actions, ready-made blueprints and dashboard cards of its own – all from one integration.

<!-- ha-marketplace:exclude-end -->

📚 **[Documentation](https://jpawlowski.github.io/hass.tibber_prices/user/)** · [Installation](https://jpawlowski.github.io/hass.tibber_prices/user/installation) · [Sensor Reference](https://jpawlowski.github.io/hass.tibber_prices/user/sensor-reference) · [Dashboard Cards](https://jpawlowski.github.io/hass.tibber_prices/user/dashboard-cards) · [Automations](https://jpawlowski.github.io/hass.tibber_prices/user/automation-examples) · [FAQ](https://jpawlowski.github.io/hass.tibber_prices/user/faq) · [Changelog](https://github.com/jpawlowski/hass.tibber_prices/releases)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/jpawlowski/hass.tibber_prices/main/docs/user/static/img/dashboard-overview-dark.jpg">
  <img src="https://raw.githubusercontent.com/jpawlowski/hass.tibber_prices/main/docs/user/static/img/dashboard-overview.jpg" width="800" alt="Dashboard with the now card as a gauge, today and tomorrow, the coming hours and parts of the day, and the price chart below">
</picture>

Want this dashboard? The `tibber_prices.get_dashboard_yaml` action builds it for your home, ready to paste into one of your dashboards: **[Complete Dashboard as a Starting Point →](https://jpawlowski.github.io/hass.tibber_prices/user/dashboard-examples#complete-dashboard-as-a-starting-point)**

## 🧩 Dashboard Cards

The integration brings its own cards. Add them from the card picker, pick your home, done.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/jpawlowski/hass.tibber_prices/main/docs/user/static/img/cards/now-dark.jpg">
  <img src="https://raw.githubusercontent.com/jpawlowski/hass.tibber_prices/main/docs/user/static/img/cards/now.jpg" width="800" alt="Now card as a tile among Home Assistant's tiles, as a gauge on today's scale and as a clock of the coming twelve hours">
</picture>

**Now Card** — the price now and what to make of it: a best price period running, cheap until, the next best price. As a tile, a gauge or a clock of the coming twelve hours, with the trend in the corner. A tap opens the details, or the whole forecast card in a window.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/jpawlowski/hass.tibber_prices/main/docs/user/static/img/cards/forecast-dark.jpg">
  <img src="https://raw.githubusercontent.com/jpawlowski/hass.tibber_prices/main/docs/user/static/img/cards/forecast.jpg" width="800" alt="Forecast card with the price now, the coming hours as bars, the parts of the day as spans, and today and tomorrow">
</picture>

**Forecast Card** — the coming hours and parts of the day like a weather forecast, in the price level's colors, with best and peak price periods underlined, and today and tomorrow on one scale. Tap any hour, part of the day or day for its details.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/jpawlowski/hass.tibber_prices/main/docs/user/static/img/cards/chart-dark.jpg">
  <img src="https://raw.githubusercontent.com/jpawlowski/hass.tibber_prices/main/docs/user/static/img/cards/chart.jpg" width="800" alt="Chart card: the price curve in the price level's colors, with the price at the cursor in the line on top">
</picture>

**Chart Card** — the price curve for the outlook, today, tomorrow or both days, in 15 or 60 minutes. Slide across it (or hold and drag on a phone) to read each price, its level and how far it lies from the average, in a line or a ring on top. Several styles to switch between, including the simple one of Tibber's app.

**Cards inside cards** — a now tile on your main dashboard opens the whole forecast with a tap and the price chart from a small icon; the editor shows each card held this way one level down, as Home Assistant's own stack cards do.

📖 **[Dashboard Cards →](https://jpawlowski.github.io/hass.tibber_prices/user/dashboard-cards)** — every option, the tile feature, and how to read the cards

<!-- ha-marketplace:exclude-start -->

## 🚀 Quick Start

### Step 1: Install the Integration

**Prerequisites:** Home Assistant 2026.12 or newer, which has the Marketplace built in (**Settings** → **Marketplace**), and a [Tibber API token](https://developer.tibber.com/settings/access-token).

In the Marketplace, open this repository and select **Download**. It loads right away, without a restart.

Click the button below to open this repository in the Marketplace:

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=jpawlowski&repository=hass.tibber_prices&category=integration)

> [!NOTE]
> The My Home Assistant redirect will first take you to a landing page. Click the button there to open your Home Assistant instance.

<details>
<summary><strong>Manual Installation (Advanced)</strong></summary>

If you prefer not to use the Marketplace:

1. Download `tibber_prices.zip` from the [latest release](https://github.com/jpawlowski/hass.tibber_prices/releases/latest)
2. Unpack it into `custom_components/tibber_prices/` in your Home Assistant configuration directory
3. Restart Home Assistant

</details>

### Step 2: Add and Configure the Integration

**Important:** Install the integration first (see Step 1).

#### Option 1: One-Click Setup (Quick)

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=tibber_prices)

Follow the setup wizard:

1. Enter your [Tibber API token](https://developer.tibber.com/settings/access-token)
2. Select your Tibber home
3. Select **Submit**

#### Option 2: Manual Configuration

1. Go to **Settings** → **Devices & Services**
2. Select **+ Add Integration**
3. Search for "Tibber Prices & Planning"
4. Follow the same setup steps as Option 1

📖 **[Full installation guide →](https://jpawlowski.github.io/hass.tibber_prices/user/installation)**

### Step 3: Adjust Settings (Optional)

See [Configuration Options](#️-configuration-options). All settings have defaults.

### Step 4: Start Using!

Key sensors are enabled by default, advanced ones are ready to enable. Find all entities in **Settings** → **Devices & Services** → **Tibber Prices & Planning**.

<!-- ha-marketplace:exclude-end -->

## ✨ Features

Most Tibber integrations give you a single price sensor. This one gives you a **complete energy optimization toolkit**:

### 🔮 Know What's Coming

- **Quarter-hourly precision** — 15-minute interval prices, not just hourly averages
- **Price forecasts** — See average prices for the next 1h, 2h, 3h, ... up to 12h ahead
- **Trend analysis** — Know if prices are rising, falling, or stable — and when the next trend change happens
- **Price trajectory** — Detect turning points before they happen (first-half vs second-half window comparison)
- **Price outlook** — Instantly see if the next hours will be cheaper or more expensive than now

### ⚡ Automate Smartly

- **Best Price & Peak Price Periods** — Intelligent binary sensors that detect the cheapest and most expensive periods of the day, with configurable flexibility, relaxation strategies, and gap tolerance ([how it works](https://jpawlowski.github.io/hass.tibber_prices/user/period-calculation))
- **Period timing sensors** — Duration, end time, remaining minutes, progress percentage, and countdown to next period — everything you need for advanced automations
- **Runtime configuration** — Adjust period detection parameters on the fly via switches and number entities, without restarting — perfect for automations that adapt to your schedule
- **5-level price classification** — VERY_CHEAP, CHEAP, NORMAL, EXPENSIVE, VERY_EXPENSIVE from Tibber's API
- **3-level price ratings** — LOW, NORMAL, HIGH based on 24h trailing average comparison

### 📊 Visualize Beautifully

- **Dashboard cards of its own** — Nothing to install, a visual editor, and you only pick your home: [Forecast, Now and Chart Card](#-dashboard-cards)
- **Dynamic icons & colors** — Every sensor adapts its icon and color to the current price state — cheap prices glow green, expensive ones turn red ([icon guide](https://jpawlowski.github.io/hass.tibber_prices/user/dynamic-icons))
- **Chart data export** — Flexible data API with filtering, resolution control, and multiple output formats for any visualization card

<details>
<summary><strong>📈 Understand Your Market</strong></summary>

- **Volatility analysis** — Know if today's prices are stable or wild (low/moderate/high/very_high)
- **Daily & rolling statistics** — Min, max, average, median for today, tomorrow, trailing 24h, and leading 24h
- **Energy & tax breakdown** — See spot price vs. tax components as sensor attributes
- **Multi-currency support** — EUR, NOK, SEK, DKK, USD, GBP with configurable base/subunit display (€ vs ct, kr vs øre)
- **Time-travel views** — Add a second device showing the same home as it was 7 days ago, or on the same date last year. Its clock runs at normal speed, so you can rehearse an automation against a day you already know the outcome of — including the moment tomorrow's prices originally appeared ([guide](https://jpawlowski.github.io/hass.tibber_prices/user/time-travel))

</details>

<details>
<summary><strong>🛡️ Built for Reliability</strong></summary>

- **Intelligent caching** — Multi-layer caching minimizes API calls, survives HA restarts, auto-invalidates at midnight
- **Self-healing price data** — Missing intervals are detected and fetched automatically
- **Quarter-hour precision updates** — Sensors refresh at :00/:15/:30/:45 boundaries, independent of API polling
- **Official API only** — Uses Tibber's [`priceInfo`](https://developer.tibber.com/docs/reference#priceinfo) and [`priceInfoRange`](https://developer.tibber.com/docs/reference#subscription) endpoints. All ratings and statistics are calculated locally.

</details>

<!-- ha-marketplace:exclude-start -->

**This integration sets up the following platforms.**

| Platform           | Description                                                                |
| ------------------ | -------------------------------------------------------------------------- |
| `sensor`           | Prices, statistics, forecasts, trends, volatility, ratings and diagnostics |
| `binary_sensor`    | Best and peak price periods, tomorrow's data, API connection               |
| `switch`, `number` | Runtime configuration of the period detection                              |

<!-- ha-marketplace:exclude-end -->

## 📊 Available Entities

The integration provides **100+ entities** across sensors, binary sensors, switches, and number entities. Here are the highlights — all key sensors are **enabled by default**:

| Category                | Highlights                                                                    | Count |
| ----------------------- | ----------------------------------------------------------------------------- | ----- |
| **💰 Prices**           | Current, next & previous interval price + rolling hour averages               | 6+    |
| **📊 Statistics**       | Daily min/max/avg for today & tomorrow, 24h trailing & leading windows        | 12+   |
| **🔮 Forecasts**        | Next 1h–12h average prices, price outlook & trajectory sensors                | 20+   |
| **📈 Trends**           | Current trend direction, next trend change time & countdown                   | 3     |
| **📉 Volatility**       | Today, tomorrow, next 24h & combined volatility levels                        | 4     |
| **🏷️ Levels & Ratings** | 5-level (API) and 3-level (computed) classification per interval, hour & day  | 12+   |
| **⏰ Period Timing**    | Best/peak: end time, duration, remaining, progress, next start                | 10+   |
| **🔌 Binary Sensors**   | Best price period, peak price period, tomorrow data available, API connection | 4+    |
| **🎛️ Runtime Config**   | Switches & numbers to adjust period detection live — no restart needed        | 14    |
| **🔧 Diagnostics**      | Data lifecycle status, home metadata, grid info, subscription status          | 15+   |

> **Every sensor includes rich attributes** — timestamps, detailed descriptions, and context data. Enable **Extended Descriptions** in the integration options to get `long_description` and `usage_tips` on every entity.

📖 **[Complete Sensor Reference →](https://jpawlowski.github.io/hass.tibber_prices/user/sensor-reference)** — All entities with descriptions, attributes, and multi-language lookup

## 🛠️ Actions

| Action                                    | What it does                                               |
| ----------------------------------------- | ---------------------------------------------------------- |
| `tibber_prices.find_cheapest_block`       | Cheapest contiguous window                                 |
| `tibber_prices.find_cheapest_hours`       | Cheapest hours, not necessarily contiguous                 |
| `tibber_prices.find_cheapest_schedule`    | Several appliances without overlap                         |
| `tibber_prices.find_most_expensive_block` | Most expensive contiguous window                           |
| `tibber_prices.find_most_expensive_hours` | Most expensive hours                                       |
| `tibber_prices.plan_charging`             | Battery or EV charging from state of charge (experimental) |
| `tibber_prices.get_price`                 | Price intervals for a time range                           |
| `tibber_prices.get_chartdata`             | Price data in chart-friendly formats                       |
| `tibber_prices.get_dashboard_yaml`        | A complete dashboard view to paste into your dashboard     |
| `tibber_prices.refresh_user_data`         | Refresh homes and subscriptions from Tibber                |

📖 **[Actions reference →](https://jpawlowski.github.io/hass.tibber_prices/user/actions)**

## 🤖 Automation Examples

<details>
<summary><strong>Run appliances when electricity is cheapest</strong></summary>

```yaml
automation:
  - alias: "Start Dishwasher During Best Price Period"
    triggers:
      - trigger: state
        entity_id: binary_sensor.tibber_best_price_period
        to: "on"
    actions:
      - action: switch.turn_on
        target:
          entity_id: switch.dishwasher
```

</details>

<details>
<summary><strong>Reduce heating while the price is rated high</strong></summary>

```yaml
automation:
  - alias: "Reduce Heating During High Prices"
    triggers:
      - trigger: state
        entity_id: sensor.tibber_current_price_rating # Disabled by default, enable it first
        to: "high"
    actions:
      - action: climate.set_temperature
        target:
          entity_id: climate.living_room
        data:
          temperature: 19
```

</details>

📖 **[More automations →](https://jpawlowski.github.io/hass.tibber_prices/user/automation-examples)** — EV charging, heat pump control, price notifications, and more

## ⚙️ Configuration Options

### During Setup

| Name             | Required | Description                                                                     |
| ---------------- | -------- | ------------------------------------------------------------------------------- |
| Tibber API token | Yes      | From [developer.tibber.com](https://developer.tibber.com/settings/access-token) |
| Tibber home      | Yes      | The home whose prices you want                                                  |

### After Setup (Options)

Open **Settings** → **Devices & Services** → **Tibber Prices & Planning** → **Configure**. There you set general and currency display options, the thresholds for price rating, price level, volatility and trend, and how best and peak price periods are found.

📖 **[Configuration guide →](https://jpawlowski.github.io/hass.tibber_prices/user/configuration)**

## 🔧 Troubleshooting

<details>
<summary><strong>Enable debug logging</strong></summary>

Add the following to your `configuration.yaml` and restart Home Assistant:

```yaml
logger:
  default: warning
  logs:
    custom_components.tibber_prices: debug
```

</details>

### Reauthentication

If your API token stops working, Home Assistant asks you to reauthenticate. Open the integration under **Settings** → **Devices & Services** and enter a new token.

### Diagnostics

For a bug report, attach the diagnostics file: **Settings** → **Devices & Services** → **Tibber Prices & Planning** → three-dot menu → **Download diagnostics**. Sensitive data is redacted.

### More Help

- 📖 **[FAQ](https://jpawlowski.github.io/hass.tibber_prices/user/faq)** — Common questions answered
- 🔧 **[Troubleshooting](https://jpawlowski.github.io/hass.tibber_prices/user/troubleshooting)** — Solving common issues
- 🐛 **[Report an Issue](https://github.com/jpawlowski/hass.tibber_prices/issues/new)** — Found a bug? Let us know
- ⭐ **[Star the repository](https://github.com/jpawlowski/hass.tibber_prices)** — If the integration saves you money or time, a star on GitHub helps others find it in the Marketplace

<!-- ha-marketplace:exclude-start -->

## 🤝 Contributing

Contributions are welcome! Please open an issue or pull request if you have suggestions or improvements. See the [Contributing Guidelines](CONTRIBUTING.md), the [Architecture Guide](docs/development/ARCHITECTURE.md), [Release Management](docs/development/RELEASE.md), and for the environment itself [Local Setup](docs/development/LOCAL_SETUP.md) and [Codespaces](docs/development/CODESPACES.md).

There are three ways to set up a development environment — expand below for full details.

<details>
<summary><strong>Development Setup</strong></summary>

Codespaces and the local Dev Container provide the same fully-configured environment with Home Assistant, Python 3.14, Node.js LTS, and all necessary tools.

### Option 1: GitHub Codespaces (Recommended) ☁️

Develop directly in your browser without installing anything locally!

1. Click the green **"Code"** button in this repository
2. Switch to the **"Codespaces"** tab
3. Click **"Create codespace on main"**
4. **Wait for setup** (2-3 minutes first time) — everything installs automatically
5. **Create a branch** before you change anything

> [!TIP]
> Codespaces gives you **60 hours/month free** for personal accounts. When you start Home Assistant (`script/develop`), port 8123 forwards automatically.

### Option 2: Local Development with VS Code 💻

#### Prerequisites

You'll need these installed locally:

- **A Docker-compatible container engine** — see options by platform:

  | Option                                                                                                                   | 🍎 macOS | 🐧 Linux | 🪟 Windows | Notes                                                                                                                                                                                                                                     |
  | ------------------------------------------------------------------------------------------------------------------------ | :------: | :------: | :--------: | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
  | [Docker Desktop](https://www.docker.com/products/docker-desktop/)                                                        |    ✅    |    ✅    |     ✅     | **Easiest starting point for all platforms.** GUI-based, well-documented, one installer. Uses WSL2 as default backend on Windows (Hyper-V also available). Installation requires admin rights; daily use does not. Free for personal use. |
  | [OrbStack](https://orbstack.dev/) ⭐                                                                                     |    ✅    |    —     |     —      | **Recommended for macOS** once Docker Desktop feels slow. Starts in ~2s, much lighter on RAM/CPU, full Docker API compatibility. Free for personal use.                                                                                   |
  | [Docker CE](https://docs.docker.com/engine/install/) (native) ⭐                                                         |    —     |    ✅    |     —      | **Recommended for Linux.** Install directly via your package manager — no VM, no GUI, no overhead. Free.                                                                                                                                  |
  | [WSL2](https://learn.microsoft.com/windows/wsl/install) + [Docker CE](https://docs.docker.com/engine/install/ubuntu/) ⭐ |    —     |    —     |     ✅     | **Recommended for Windows** once you're comfortable with WSL2. Docker runs natively inside WSL2 — no GUI overhead. Requires one-time WSL2 setup. Free.                                                                                    |
  | [Rancher Desktop](https://rancherdesktop.io/)                                                                            |    ✅    |    ✅    |     ✅     | Open source by SUSE. GUI-based, uses WSL2 on Windows. Good alternative to Docker Desktop. Free.                                                                                                                                           |
  | [Colima](https://github.com/abiosoft/colima)                                                                             |    ✅    |    ✅    |     —      | CLI-only, very lightweight. Good for terminal-focused workflows. Free.                                                                                                                                                                    |

- **VS Code** with the [Dev Containers extension](https://marketplace.visualstudio.com/items?itemName=ms-vscode-remote.remote-containers)
- **Git** — macOS and Linux usually have it already; see below if not, or to get a newer version:
  - **🍎 macOS:** The system Git (`xcode-select --install`) works fine. Recommended: `brew install git` ([Homebrew](https://brew.sh/)) for a current version.
  - **🐧 Linux:** Usually pre-installed. If not: `sudo apt install git` (or your distro's equivalent).
  - **🪟 Windows + WSL2 ⭐:** Install Git _inside WSL2_ with `sudo apt install git`. Git on Windows itself is not needed — VS Code clones and operates entirely within WSL2.
  - **🪟 Windows + Docker Desktop:** Install via `winget install Git.Git` or download [Git for Windows](https://git-scm.com/download/win).
- **Hardware** — the devcontainer runs a full Home Assistant instance including Python tooling:

  |          | Minimum    | Recommended                           |
  | -------- | ---------- | ------------------------------------- |
  | **RAM**  | 8 GB       | 16 GB or more                         |
  | **CPU**  | 4 cores    | 8 cores or more                       |
  | **Disk** | 10 GB free | 20 GB free (SSD strongly recommended) |

> [!TIP]
> **Not sure which Docker option to pick?** Start with [Docker Desktop](https://www.docker.com/products/docker-desktop/) — it works on all platforms, has a GUI, and needs no extra setup. The ⭐ options are faster alternatives once you're comfortable. macOS and Linux offer the best devcontainer experience — containers run with no extra VM layer and file I/O is fast. Windows works well too; this integration uses named container volumes (files live inside WSL2, not on the Windows drive) to keep performance acceptable.

> [!NOTE]
> **New to Dev Containers?** See the [VS Code Dev Containers documentation](https://code.visualstudio.com/docs/devcontainers/containers#_system-requirements) for system requirements and how to install the extension. **Once the extension is installed, you're done** — this repository already ships a complete devcontainer configuration. You don't need to follow the rest of the VS Code guide; the setup steps below are all that's needed.

#### Setup Steps

1. **Clone in a Dev Container:**

   **🍎 macOS / 🐧 Linux:** Clone the repository and open the folder in VS Code → click **"Reopen in Container"** when prompted (or `F1` → **"Dev Containers: Reopen in Container"**).

   **🪟 Windows:** In VS Code, press `F1` → **"Dev Containers: Clone Repository in Named Container Volume..."** and enter the repository URL. This keeps files inside WSL2 for best I/O performance.

2. Wait for the container to build (2-3 minutes first time)

3. **Create a branch** before you change anything

4. **Start developing**:

   ```bash
   script/develop  # Home Assistant runs at http://localhost:8123
   ```

> [!NOTE]
> Both Codespaces and local DevContainer provide the exact same experience. The only difference is where the container runs (GitHub's cloud vs. your machine).

### Option 3: Without a Dev Container 🧑‍💻

Claude Code, Codex, OpenCode or GitHub Copilot can work on the repository directly — on your machine or in their
cloud environments. When a session starts, the agent's hook prepares the checkout: in a Claude Code cloud session it
installs everything by itself, and Codex cloud picks up the install command from `AGENTS.md`. Nothing has to be
configured in the cloud environment.

On your own machine you need git, bash 4.4 or newer, Node.js and [mise](https://mise.jdx.dev/getting-started.html)
(or at least [uv](https://docs.astral.sh/uv/)); on Windows, work inside WSL2. Then run:

```bash
script/setup/bootstrap  # Python, the tools from mise.toml, Home Assistant and the test dependencies
script/develop          # Home Assistant runs at http://localhost:8123
```

</details>

<!-- ha-marketplace:exclude-end -->

---

## 🤖 AI-Assisted Development

> [!NOTE]
> **Transparency Notice:** This integration is developed with AI coding agents (GitHub Copilot, Claude, and others).
> AI assistance by itself neither guarantees nor rules out software quality. See [`AI_POLICY.md`](AI_POLICY.md).
>
> - **AI assistance:** predominant
> - **Human review:** partial
> - **Automated tests:** linting (Ruff), type checking (Pyright), hassfest and a pytest suite in CI
> - **Real-device or service testing:** runs daily in the maintainer's own Home Assistant with a real Tibber account
> - **Work behind it:** in development since April 2025, released since November 2025
> - **Maturity and known limitations:** before 1.0, so breaking changes can happen; `plan_charging` is experimental; see [Known limitations](https://jpawlowski.github.io/hass.tibber_prices/user/known-limitations)
>
> If you encounter unexpected behavior, please [open an issue](https://github.com/jpawlowski/hass.tibber_prices/issues/new) on GitHub.

---

## 📄 License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.

<!-- ha-marketplace:exclude-start -->

---

**Made with ❤️ by [@jpawlowski][user_profile]**

---

<!-- ha-marketplace:exclude-end -->

[checks]: https://github.com/jpawlowski/hass.tibber_prices/actions/workflows/lint.yml
[checks-shield]: https://img.shields.io/github/actions/workflow/status/jpawlowski/hass.tibber_prices/lint.yml?branch=main&label=checks&style=for-the-badge
[releases]: https://github.com/jpawlowski/hass.tibber_prices/releases
[releases-shield]: https://img.shields.io/github/release/jpawlowski/hass.tibber_prices.svg?style=for-the-badge
[commits-shield]: https://img.shields.io/github/commit-activity/y/jpawlowski/hass.tibber_prices.svg?style=for-the-badge
[commits]: https://github.com/jpawlowski/hass.tibber_prices/commits/main
[license-shield]: https://img.shields.io/github/license/jpawlowski/hass.tibber_prices.svg?style=for-the-badge
[maintenance-shield]: https://img.shields.io/badge/maintainer-%40jpawlowski-blue.svg?style=for-the-badge
[user_profile]: https://github.com/jpawlowski
