"""The ApexCharts card that get_apexcharts_yaml generates."""

import json
from pathlib import Path
import re
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from custom_components.tibber_prices.service_actions.apexcharts import card as apex_card, notifications
from homeassistant.exceptions import ServiceValidationError

CUSTOM_TRANSLATIONS = Path(__file__).parents[2] / "custom_components" / "tibber_prices" / "custom_translations"
ENTITY_KEYS = (
    "lowest_price_today",
    "average_price_today",
    "highest_price_today",
    "current_interval_price",
    "tomorrow_data_available",
    "chart_metadata",
)


def _registry_entries(disabled: frozenset[str] = frozenset()) -> list[MagicMock]:
    entities = []
    for key in ENTITY_KEYS:
        entity = MagicMock(
            config_entry_id="abc",
            config_subentry_id="view1",
            domain="sensor",
            unique_id=f"abc_view1_{key}",
            disabled_by="user" if key in disabled else None,
        )
        entity.entity_id = f"sensor.view_{key}"
        entities.append(entity)
    return entities


async def _card(
    view_id: str = "device123", *, title: bool = True, disabled: frozenset[str] = frozenset(), **data: Any
) -> dict[str, Any]:
    target = MagicMock()
    target.entry.entry_id = "abc"
    target.entry.options = {}
    target.subentry = MagicMock(subentry_id="view1") if view_id else None
    target.coordinator.headless = False
    target.coordinator.data = {"currency": "EUR"}
    hass = MagicMock()
    hass.config.language = "en"
    with (
        patch.object(apex_card, "resolve_service_target", return_value=target),
        patch.object(apex_card, "async_get_entity_registry"),
        patch.object(apex_card, "async_entries_for_config_entry", return_value=_registry_entries(disabled)),
        patch.object(apex_card, "async_load_translations"),
        patch.object(apex_card, "get_display_unit_string", return_value="ct/kWh"),
    ):
        return await apex_card.async_build_apexcharts_card(
            hass, {"entry_id": "abc", "view_id": view_id, **data}, notify=False, title=title
        )


def _service_data(generator: str) -> dict[str, Any]:
    """The get_chartdata call of a data_generator."""
    call = re.search(r"hass\.callWS\((\{.*\})\);", generator)
    assert call is not None
    return json.loads(call.group(1))["service_data"]


@pytest.mark.unit
async def test_chart_data_comes_from_the_view() -> None:
    """Every series, overlays included, asks get_chartdata for the view, not for live data."""
    card = await _card("device123", day="today", highlight_peak_price=True)
    calls = [_service_data(series["data_generator"]) for series in card["series"]]

    assert [series["id"] for series in card["series"]] == ["best_price", "peak_price", "price", "low", "normal", "high"]
    assert all(call["view_id"] == "device123" and call["day"] == ["today"] for call in calls)


@pytest.mark.unit
async def test_live_chart_asks_for_no_view() -> None:
    """Without a view, the data calls name none."""
    card = await _card("", day="today")
    assert not any("view_id" in _service_data(series["data_generator"]) for series in card["series"])


@pytest.mark.unit
async def test_no_series_extends_past_its_data() -> None:
    """ApexCharts Card 3 draws a line or area on to the end of the chart unless told otherwise."""
    card = await _card(day="tomorrow", highlight_peak_price=True)
    assert all(series["extend_to"] is False for series in card["series"])


@pytest.mark.unit
@pytest.mark.parametrize("day", ["rolling_window", "rolling_window_autozoom", None])
async def test_rolling_window_needs_no_config_template_card(day: str | None) -> None:
    """The window follows tomorrow's prices in the card's own code, and asks for get_chartdata's rolling days."""
    card = await _card(**({"day": day} if day else {}))
    text = json.dumps(card)

    assert card["type"] == "custom:apexcharts-card"
    assert "sensor.view_tomorrow_data_available" in text
    assert "${v_" not in text  # No config-template-card variable left
    assert card["yaxis"][0]["min"].startswith("[[[")
    assert not any("day" in _service_data(series["data_generator"]) for series in card["series"])


@pytest.mark.unit
async def test_switchable_resolution_swaps_every_series_to_hourly() -> None:
    """The 60 min preset fetches every series again in hourly resolution."""
    card = await _card(day="today", resolution="switchable")
    presets = card["range_selector"]["presets"]
    hourly = presets[1]["config"]["series"]

    assert [preset["name"] for preset in presets] == ["15min", "60min"]
    assert {_service_data(series["data_generator"])["resolution"] for series in card["series"]} == {"interval"}
    assert [series["id"] for series in hourly] == [series["id"] for series in card["series"]]
    assert {_service_data(series["data_generator"])["resolution"] for series in hourly} == {"hourly"}


@pytest.mark.unit
async def test_switchable_day_offers_every_period_in_one_card() -> None:
    """One card with a preset per period, which fetches all three days once."""
    card = await _card(day="switchable")

    assert [preset["name"] for preset in card["range_selector"]["presets"]] == [
        "outlook",
        "today",
        "tomorrow",
        "two_days",
    ]
    assert {tuple(_service_data(series["data_generator"])["day"]) for series in card["series"]} == {
        ("yesterday", "today", "tomorrow")
    }


@pytest.mark.unit
async def test_a_card_without_title_keeps_it_out_of_every_preset() -> None:
    """A chart in a tab that names it has no title, not even after switching to 60 min."""
    card = await _card(day="today", resolution="switchable", title=False)
    assert "title" not in card["header"]
    assert all("header" not in preset.get("config", {}) for preset in card["range_selector"]["presets"])


@pytest.mark.unit
async def test_disabled_sensors_are_left_out() -> None:
    """A disabled sensor has no state: the price follows a daily sensor, the window falls back to a fixed span."""
    card = await _card(day="rolling_window", disabled=frozenset({"current_interval_price", "tomorrow_data_available"}))
    text = json.dumps(card)

    assert "sensor.view_current_interval_price" not in text
    assert "sensor.view_tomorrow_data_available" not in text
    price = next(s for s in card["series"] if s["id"] == "price")
    assert price["entity"] == "sensor.view_lowest_price_today"
    assert price["show"]["in_header"] == "before_now"


@pytest.mark.unit
@pytest.mark.parametrize(
    ("data", "header"),
    [
        pytest.param({"day": "tomorrow"}, "raw", id="tomorrow"),
        pytest.param({"day": "tomorrow", "price_source": "energy"}, "before_now", id="tomorrow-energy"),
        pytest.param({"day": "today"}, "before_now", id="today"),
        pytest.param({"day": "today", "resolution": "hourly"}, "before_now", id="today-hourly"),
    ],
)
async def test_header_price_follows_the_span(data: dict[str, Any], header: str) -> None:
    """A span after now has no current price in its data: the header reads the sensor, if its total fits."""
    card = await _card(**data)

    assert next(s for s in card["series"] if s["id"] == "price")["show"]["in_header"] == header


@pytest.mark.unit
async def test_switchable_day_reads_the_sensor_only_for_tomorrow() -> None:
    """Only the Tomorrow preset switches the header to the sensor."""
    card = await _card(day="switchable")
    headers = {p["name"]: p["config"].get("series") for p in card["range_selector"]["presets"]}

    assert next(s for s in card["series"] if s["id"] == "price")["show"]["in_header"] == "before_now"
    assert headers == {
        "outlook": None,
        "today": None,
        "tomorrow": [{"id": "price", "show": {"in_header": "raw"}}],
        "two_days": None,
    }


@pytest.mark.unit
async def test_period_and_resolution_cannot_both_switch() -> None:
    """A card has one range selector: it switches the period or the resolution, not both."""
    with pytest.raises(ServiceValidationError) as raised:
        await _card(day="switchable", resolution="switchable")
    assert raised.value.translation_key == "apexcharts_two_switches"


@pytest.mark.unit
@pytest.mark.parametrize("language", ["de", "en", "nb", "nl", "sv"])
def test_missing_cards_notification_fills_every_placeholder(language: str) -> None:
    """The notice lists the cards with their Marketplace links and leaves no placeholder behind."""
    texts = json.loads((CUSTOM_TRANSLATIONS / f"{language}.json").read_text(encoding="utf-8"))

    def lookup(path: list[str], _language: str) -> Any:
        node: Any = texts
        for key in path:
            node = node[key]
        return node

    card = f"- [apexcharts-card]({notifications.CUSTOM_CARDS['apexcharts-card']})"
    with patch.object(notifications, "get_translation", side_effect=lookup):
        message = notifications.missing_cards_notification(language, [card])["message"]

    assert card in message
    assert "redirect/marketplace_repository/" in card
    assert "Marketplace" in message.replace(card, "")
    assert not re.search(r"\{\w+\}", message)
