"""The custom cards the generated YAML needs, and what get_apexcharts_yaml tells the user."""

from typing import TYPE_CHECKING, Any, Final

from custom_components.tibber_prices.utils.translations import get_translation

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_MARKETPLACE_REPOSITORY: Final = "https://my.home-assistant.io/redirect/marketplace_repository/?category=plugin"

# Custom cards the generated YAML can use (resource URL fragment), with their repository in the Marketplace
CUSTOM_CARDS: Final = {
    "apexcharts-card": f"{_MARKETPLACE_REPOSITORY}&owner=RomRider&repository=apexcharts-card",
    "tabdeck-card": f"{_MARKETPLACE_REPOSITORY}&owner=tempus2016&repository=tabdeck-card",
}


def check_custom_cards_installed(hass: Any) -> dict[str, bool]:
    """Return which of the custom cards are dashboard resources."""
    installed_cards = dict.fromkeys(CUSTOM_CARDS, False)
    lovelace_data = hass.data.get("lovelace")
    resources = getattr(lovelace_data, "resources", None)
    # The collection's async_items() can't be awaited here; its data holds the same items
    data = getattr(resources, "data", None)
    if isinstance(data, dict):
        for resource in data.values():
            url = resource.get("url", "") if isinstance(resource, dict) else ""
            for card in CUSTOM_CARDS:
                if card in url:
                    installed_cards[card] = True
    return installed_cards


def _texts(key: str, language: str) -> dict[str, str]:
    path = ["apexcharts", "notification", key]
    return {
        part: get_translation([*path, part], language) or get_translation([*path, part], "en") or ""
        for part in ("title", "message")
    }


def metadata_sensor_notification(language: str) -> dict[str, str]:
    """Return the notice that the Chart Metadata sensor, which scales the price axis, is disabled."""
    return _texts("metadata_sensor_unavailable", language)


def missing_cards_notification(language: str, missing_cards: list[str]) -> dict[str, str]:
    """Return the notice that lists the custom cards to install, one Markdown link each."""
    texts = _texts("missing_cards", language)
    texts["message"] = texts["message"].replace("{cards}", "\n".join(missing_cards))
    return texts


async def async_notify_issues(hass: HomeAssistant, entry_id: str, language: str, *, metadata_disabled: bool) -> None:
    """Tell the user what the chart lacks: the Chart Metadata sensor, custom cards to install."""
    notices = []
    if metadata_disabled:
        notices.append((metadata_sensor_notification(language), f"tibber_prices_chart_metadata_{entry_id}"))
    if not check_custom_cards_installed(hass)["apexcharts-card"]:
        card = f"[apexcharts-card]({CUSTOM_CARDS['apexcharts-card']})"
        notices.append((missing_cards_notification(language, [card]), f"tibber_prices_missing_cards_{entry_id}"))
    for texts, notification_id in notices:
        await hass.services.async_call(
            "persistent_notification",
            "create",
            {"message": texts["message"], "title": texts["title"], "notification_id": notification_id},
        )
