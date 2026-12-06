"""
Translation lookup for the integration's own strings.

The standard strings in `translations/` come from Home Assistant's translation helper, which caches them and fills a
key the requested language lacks with its English text. The strings Home Assistant's schema has no place for live in
`custom_translations/`, which this module reads itself, in the executor, once per language.

Both are loaded by `async_load_translations()` (at setup and in the service actions that write labels) and then read
synchronously with `get_translation()`, so entities and formatters never wait for a file.
"""

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from custom_components.tibber_prices.const import ATTRIBUTION, DOMAIN, HOME_TYPES, LOGGER
from homeassistant.helpers.translation import async_get_translations

if TYPE_CHECKING:
    from collections.abc import Sequence

    from homeassistant.core import HomeAssistant

CUSTOM_TRANSLATIONS_DIR = Path(__file__).parent.parent / "custom_translations"

# The categories of translations/ that get_translation() can read; any other standard key returns None there
STANDARD_CATEGORIES = ("common", "selector")

_STANDARD_PREFIX = f"component.{DOMAIN}."

# Per language: standard strings flattened to "<category>.<key>...", as Home Assistant returns them
_STANDARD_CACHE: dict[str, dict[str, str]] = {}

# Per language: the nested content of custom_translations/<language>.json
_CUSTOM_CACHE: dict[str, dict] = {}


def _read_custom_file(directory: Path, language: str) -> dict:
    """Read a language file from the directory, falling back to English; runs in the executor."""
    file_path = directory / f"{language}.json"
    if not file_path.exists():
        file_path = directory / "en.json"
        if not file_path.exists():
            LOGGER.debug("No translations found at %s", file_path)
            return {}
    try:
        translations = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as err:
        LOGGER.warning("Error loading translations file %s: %s", file_path, err)
        return {}
    if not isinstance(translations, dict):
        LOGGER.warning("Translations file %s does not hold an object", file_path)
        return {}
    return translations


async def async_load_custom_translations(hass: HomeAssistant, language: str) -> dict:
    """Return the custom translations of a language, reading the file in the executor on first use."""
    if language not in _CUSTOM_CACHE:
        _CUSTOM_CACHE[language] = await hass.async_add_executor_job(
            _read_custom_file, CUSTOM_TRANSLATIONS_DIR, language
        )
    return _CUSTOM_CACHE[language]


async def async_load_standard_translations(hass: HomeAssistant, language: str) -> dict[str, str]:
    """
    Copy the standard strings of a language from Home Assistant's translation cache.

    Keys are flattened without the `component.tibber_prices.` prefix, e.g. `selector.day.options.today`. Home
    Assistant has already filled the keys the language lacks with English.
    """
    strings: dict[str, str] = {}
    for category in STANDARD_CATEGORIES:
        translations = await async_get_translations(hass, language, category, {DOMAIN})
        strings.update({key.removeprefix(_STANDARD_PREFIX): value for key, value in translations.items()})
    _STANDARD_CACHE[language] = strings
    return strings


async def async_load_translations(hass: HomeAssistant, language: str) -> None:
    """Load the standard and custom translations of a language and of English into the caches."""
    for lang in dict.fromkeys(("en", language)):
        await async_load_standard_translations(hass, lang)
        await async_load_custom_translations(hass, lang)


def _navigate_dict(d: dict, keys: Sequence[str]) -> Any:
    """Navigate through nested dict following the keys path."""
    current = d
    for key in keys:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def get_standard_translation(path: Sequence[str], language: str = "en") -> str | None:
    """Get a cached standard string by path, falling back to English when the language was never loaded."""
    key = ".".join(map(str, path))
    strings = _STANDARD_CACHE.get(language) or _STANDARD_CACHE.get("en", {})
    return strings.get(key)


def get_custom_translation(path: Sequence[str], language: str = "en") -> Any:
    """Get a value by path from the cached custom translations only, falling back to English."""
    if language in _CUSTOM_CACHE:
        result = _navigate_dict(_CUSTOM_CACHE[language], path)
        if result is not None:
            return result
    if language != "en" and "en" in _CUSTOM_CACHE:
        return _navigate_dict(_CUSTOM_CACHE["en"], path)
    return None


def get_translation(path: Sequence[str], language: str = "en") -> Any:
    """
    Get a translation value by path synchronously from the caches.

    Standard strings are looked up first, then the custom translations, which can also return a nested section.

    Args:
        path: A sequence of keys defining the path to the translation value
        language: The language code (defaults to English)

    Returns:
        The translation value if found in a cache, None otherwise

    """
    result = get_standard_translation(path, language)
    if result is None:
        result = get_custom_translation(path, language)
    if result is None:
        LOGGER.debug("Translation key '%s' not found for language %s", path, language)
    return result


async def async_get_translation(hass: HomeAssistant, path: Sequence[str], language: str = "en") -> Any:
    """
    Get a translation value by path, loading what it needs.

    Standard strings are asked from Home Assistant's translation helper, then the custom translations are read.

    Args:
        hass: HomeAssistant instance
        path: A sequence of keys defining the path to the translation value
        language: The language code (defaults to English)

    Returns:
        The translation value if found, None otherwise

    """
    if path:
        standard = await async_get_translations(hass, language, str(path[0]), {DOMAIN})
        if (value := standard.get(_STANDARD_PREFIX + ".".join(map(str, path)))) is not None:
            return value
    await async_load_custom_translations(hass, "en")
    await async_load_custom_translations(hass, language)
    return get_custom_translation(path, language)


def _entity_field(entity_data: Any, field: str) -> str | None:
    """Pick a field from an entity's custom translation, which may be a plain description string."""
    if isinstance(entity_data, str) and field == "description":
        return entity_data
    if isinstance(entity_data, dict) and field in entity_data:
        return entity_data[field]
    return None


async def async_get_entity_description(
    hass: HomeAssistant,
    entity_type: str,
    entity_key: str,
    language: str = "en",
    field: str = "description",
) -> str | None:
    """
    Get a specific field from the entity's custom translations asynchronously.

    Args:
        hass: HomeAssistant instance
        entity_type: The type of entity (sensor, binary_sensor, etc.)
        entity_key: The key of the entity
        language: The language code (defaults to English)
        field: The field to retrieve (description, long_description, usage_tips)

    Returns:
        The requested field's value if found, None otherwise

    """
    return _entity_field(await async_get_translation(hass, [entity_type, entity_key], language), field)


def get_entity_description(
    entity_type: str,
    entity_key: str,
    language: str = "en",
    field: str = "description",
) -> str | None:
    """
    Get entity description synchronously from the cache.

    Args:
        entity_type: The type of entity
        entity_key: The key of the entity
        language: The language code
        field: The field to retrieve

    Returns:
        The requested field's value if found in cache, None otherwise

    """
    return _entity_field(get_translation([entity_type, entity_key], language), field)


def get_attribution(language: str) -> str:
    """Return the data source notice every entity of this integration shows, in the given language."""
    return get_translation(["attribution"], language) or ATTRIBUTION


def get_home_type_translation(home_type: str, language: str = "en") -> str | None:
    """
    Get a localized translation for a home type synchronously from the cache.

    Args:
        home_type: The home type (e.g., APARTMENT, HOUSE, etc.)
        language: The language code (defaults to English)

    Returns:
        The localized home type if found in cache, fallback to HOME_TYPES dict, or None

    """
    translated = get_translation(["home_types", home_type], language)
    if translated:
        return translated
    fallback = HOME_TYPES.get(home_type)
    LOGGER.debug(
        "No translation found for home type '%s' in language '%s', using fallback: %s. Loaded languages: %s",
        home_type,
        language,
        fallback,
        list(_CUSTOM_CACHE),
    )
    return fallback
