#!/usr/bin/env python3
"""Create or update the demo dashboards in the dev instance.

"tibber-demo" comes from the get_dashboard_yaml action: it is what users get, so demo,
screenshots and the action never drift apart. "tibber-cards" shows the integration's own cards
one view each (cards.yaml next to this script), for the Dashboard Cards page. Both are regular
UI dashboards (stored in .storage), created on the first run.

Usage: ./script/docs/demo/render-dashboard.py [--entry-title "Winterfell Castle 1"] [--lang de] [--url http://localhost:8123]

Token: HA_TOKEN, else the dev token script/ha uses (an instance on this machine only).
"""

import argparse
import asyncio
import itertools
from pathlib import Path
import sys
from typing import Any

import aiohttp
import yaml

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "script" / ".lib"))

from ha_cli.client import HaError, default_url, read_token  # noqa: E402 - Needs script/.lib on sys.path first.

DASHBOARD = {"url_path": "tibber-demo", "title": "Tibber Demo", "icon": "mdi:flash", "show_in_sidebar": True}
APEX_DASHBOARD = {
    "url_path": "tibber-demo-apex",
    "title": "Tibber Demo (ApexCharts)",
    "icon": "mdi:chart-bell-curve",
    "show_in_sidebar": False,
}
# View path -> get_apexcharts_yaml data, one card each in tibber-demo-apex
APEX_EXAMPLES = {
    "rating-level": {"day": "rolling_window", "level_type": "rating_level", "highlight_best_price": True},
    "switchable": {
        "day": "switchable",
        "level_type": "level",
        "highlight_best_price": True,
        "highlight_peak_price": True,
    },
}
CARDS_DASHBOARD = {"url_path": "tibber-cards", "title": "Tibber Cards", "icon": "mdi:cards", "show_in_sidebar": True}
CARDS_TEMPLATE = Path(__file__).resolve().parent / "cards.yaml"


class HomeAssistant:
    """Minimal websocket client: authenticate, then send commands one at a time."""

    def __init__(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        """Keep the authenticated websocket."""
        self.ws = ws
        self.ids = itertools.count(1)

    async def command(self, message_type: str, **data: Any) -> Any:
        """Send a command and return its result, or exit with HA's error."""
        await self.ws.send_json({"id": next(self.ids), "type": message_type, **data})
        reply = await self.ws.receive_json()
        if not reply.get("success"):
            sys.exit(f"{message_type} failed: {reply.get('error')}")
        return reply["result"]


async def authenticate(ws: aiohttp.ClientWebSocketResponse, token: str) -> HomeAssistant:
    """Authenticate on the websocket API with a long-lived access token."""
    await ws.receive_json()  # auth_required
    await ws.send_json({"type": "auth", "access_token": token})
    if (await ws.receive_json()).get("type") != "auth_ok":
        sys.exit("Authentication failed, check HA_TOKEN")
    return HomeAssistant(ws)


async def render(url: str, token: str, entry_title: str, language: str | None) -> None:
    """Generate the views for the demo home and save them as the demo dashboard."""
    async with aiohttp.ClientSession() as session, session.ws_connect(f"{url}/api/websocket") as ws:
        ha = await authenticate(ws, token)
        entries = await ha.command("config_entries/get", domain="tibber_prices")
        entry_id = next((e["entry_id"] for e in entries if e["title"] == entry_title), None)
        if entry_id is None:
            sys.exit(f"No tibber_prices config entry titled {entry_title!r} found")

        result = await ha.command(
            "call_service",
            domain="tibber_prices",
            service="get_dashboard_yaml",
            service_data={"entry_id": entry_id, **({"language": language} if language else {})},
            return_response=True,
        )
        response = result["response"]
        for key in ("missing_entities", "missing_cards"):
            if key in response:
                sys.stderr.write(f"Warning: {key}: {response[key]}\n")

        await save(ha, DASHBOARD, response["views"])
        # The same with ApexCharts for the charts, for the screenshots of the chart alternative
        result = await ha.command(
            "call_service",
            domain="tibber_prices",
            service="get_dashboard_yaml",
            service_data={
                "entry_id": entry_id,
                "chart_card": "apexcharts",
                **({"language": language} if language else {}),
            },
            return_response=True,
        )
        # Single cards from get_apexcharts_yaml, for the chart examples the dashboard doesn't show
        examples = []
        for path, service_data in APEX_EXAMPLES.items():
            card = await ha.command(
                "call_service",
                domain="tibber_prices",
                service="get_apexcharts_yaml",
                service_data={"entry_id": entry_id, **service_data, **({"language": language} if language else {})},
                return_response=True,
            )
            examples.append(
                {
                    "title": path,
                    "path": path,
                    "type": "sections",
                    "max_columns": 2,
                    "sections": [
                        {
                            "type": "grid",
                            "column_span": 2,
                            "cards": [{**card["response"], "grid_options": {"columns": "full"}}],
                        }
                    ],
                }
            )
        await save(ha, APEX_DASHBOARD, [*result["response"]["views"], *examples])
        # The home's own entities (not a time-travel view's), by translation key
        registry = await ha.command("config/entity_registry/list")
        home = {
            e["translation_key"]: e
            for e in registry
            if e["config_entry_id"] == entry_id
            and not e.get("config_subentry_id")
            and e.get("translation_key")
            and not e.get("disabled_by")
        }
        views = resolve(yaml.safe_load(CARDS_TEMPLATE.read_text(encoding="utf-8"))["views"], home)
        await save(ha, CARDS_DASHBOARD, views)
    for dashboard in (DASHBOARD, APEX_DASHBOARD, CARDS_DASHBOARD):
        sys.stdout.write(f"Saved {url}/{dashboard['url_path']}\n")


async def save(ha: HomeAssistant, dashboard: dict[str, Any], views: list[Any]) -> None:
    """Save the views as the dashboard, creating it on the first run."""
    dashboards = await ha.command("lovelace/dashboards/list")
    if not any(d["url_path"] == dashboard["url_path"] for d in dashboards):
        await ha.command("lovelace/dashboards/create", mode="storage", require_admin=False, **dashboard)
    config = {"title": dashboard["title"], "views": views}
    await ha.command("lovelace/config/save", url_path=dashboard["url_path"], config=config)


def resolve(node: Any, home: dict[str, dict[str, Any]]) -> Any:
    """Replace "entity:<key>" and "device:<key>" with the home's entity ID or device ID."""
    if isinstance(node, dict):
        return {key: resolve(value, home) for key, value in node.items()}
    if isinstance(node, list):
        return [resolve(value, home) for value in node]
    if isinstance(node, str) and node.startswith(("entity:", "device:")):
        kind, key = node.split(":", 1)
        if key not in home:
            sys.exit(f"cards.yaml: the demo home has no enabled entity {key!r}")
        return home[key]["entity_id" if kind == "entity" else "device_id"]
    return node


def main() -> None:
    """Read the token and render the dashboard."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--entry-title", default="Winterfell Castle 1")
    parser.add_argument("--lang", help="Language of the labels (default: the system language of HA)")
    parser.add_argument("--url", default=default_url())
    args = parser.parse_args()

    try:
        token = read_token(args.url)
    except HaError as err:
        sys.exit(str(err))
    asyncio.run(render(args.url.rstrip("/"), token, args.entry_title, args.lang))


if __name__ == "__main__":
    main()
