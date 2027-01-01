"""The language of the texts a dialog puts together itself, which has to be that of the person who sees it."""

from typing import TYPE_CHECKING

from custom_components.tibber_prices.const import TRANSLATION_LANGUAGES
from custom_components.tibber_prices.utils.translations import async_load_translations
from homeassistant.components.frontend.storage import async_user_store
from homeassistant.helpers.http import current_request

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def async_load_dialog_language(hass: HomeAssistant) -> str:
    """
    Return the language of whoever sent the current request, with its translations loaded.

    It is the one chosen in the profile, else the first one of the browser, as the frontend does it, else the one of
    Home Assistant. What is stored, such as the title of an entry, has the language of Home Assistant instead, as
    everybody sees it.
    """
    chosen = None
    if (request := current_request.get()) is not None:
        if (user := request.get("hass_user")) is not None:
            store = await async_user_store(hass, user.id)
            chosen = (store.data.get("language") or {}).get("language")
        chosen = chosen or request.headers.get("Accept-Language", "").split(",")[0].split(";")[0].strip()
    if not chosen or chosen == "*":
        chosen = hass.config.language or "en"
    base = chosen.partition("-")[0].lower()
    language = "nb" if base == "no" else base
    if language not in TRANSLATION_LANGUAGES:
        language = "en"
    await async_load_translations(hass, language)
    return language
