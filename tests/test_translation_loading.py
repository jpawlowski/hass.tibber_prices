"""Tests for loading the integration's translations into the caches."""

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest

from custom_components.tibber_prices.utils import translations
from homeassistant.core import HomeAssistant


@pytest.fixture(autouse=True)
def empty_caches() -> Iterator[None]:
    """Start every test with empty translation caches and restore them afterwards."""
    with (
        patch.dict(translations._CUSTOM_CACHE, clear=True),  # noqa: SLF001 - The cache has no public reset.
        patch.dict(translations._STANDARD_CACHE, clear=True),  # noqa: SLF001 - The cache has no public reset.
    ):
        yield


async def test_custom_files_are_read_in_the_executor(hass: HomeAssistant) -> None:
    """The custom file check and read run in an executor job once per language, then come from the cache."""
    with patch.object(hass, "async_add_executor_job", wraps=hass.async_add_executor_job) as executor:
        custom = await translations.async_load_custom_translations(hass, "de")
        await translations.async_load_custom_translations(hass, "de")

    assert executor.call_count == 1
    assert custom
    assert translations.get_custom_translation(["time_units"], "de") == custom["time_units"]


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        pytest.param("de", "Heute", id="german"),
        pytest.param("en", "Today", id="english"),
        pytest.param("xx", "Today", id="unknown-language-falls-back-to-english"),
    ],
)
async def test_standard_string_comes_from_home_assistant(hass: HomeAssistant, language: str, expected: str) -> None:
    """A standard string is served in the language from Home Assistant's helper, and in English for an unknown one."""
    await translations.async_load_translations(hass, language)

    assert translations.get_translation(["selector", "day", "options", "today"], language) == expected
    assert await translations.async_get_translation(hass, ["selector", "day", "options", "today"], language) == expected


async def test_standard_strings_come_first_then_custom_ones(hass: HomeAssistant) -> None:
    """get_translation() reads a standard key flat and a custom section nested, with the English fallback."""
    await translations.async_load_translations(hass, "de")

    assert translations.get_translation(["common", "override_warning_and"], "de")
    assert isinstance(translations.get_translation(["dashboard"], "de"), dict)
    assert translations.get_attribution("de") == translations.get_custom_translation(["attribution"], "de")
    assert translations.get_translation(["no", "such", "key"], "de") is None


async def test_a_language_never_loaded_reads_english(hass: HomeAssistant) -> None:
    """A synchronous read in a language nobody loaded returns the English text instead of nothing."""
    await translations.async_load_translations(hass, "en")

    assert translations.get_translation(["selector", "day", "options", "today"], "sv") == "Today"


async def test_an_unknown_custom_language_falls_back_to_english(hass: HomeAssistant, tmp_path: Path) -> None:
    """A language without its own custom file reads the English one."""
    (tmp_path / "en.json").write_text('{"greeting": "hello"}', encoding="utf-8")

    with patch.object(translations, "CUSTOM_TRANSLATIONS_DIR", tmp_path):
        assert await translations.async_load_custom_translations(hass, "xx") == {"greeting": "hello"}


@pytest.mark.parametrize(
    ("content", "message"),
    [
        pytest.param(b"{not json", "Error loading translations file", id="invalid-json"),
        pytest.param(b"\xff\xfe\xfa", "Error loading translations file", id="invalid-utf8"),
        pytest.param(b"[1, 2]", "does not hold an object", id="not-an-object"),
    ],
)
async def test_an_unreadable_file_gives_no_translations(
    hass: HomeAssistant, tmp_path: Path, caplog: pytest.LogCaptureFixture, content: bytes, message: str
) -> None:
    """A broken custom file is logged and leaves the language without translations."""
    (tmp_path / "en.json").write_bytes(content)

    with patch.object(translations, "CUSTOM_TRANSLATIONS_DIR", tmp_path):
        assert await translations.async_load_custom_translations(hass, "en") == {}
    assert message in caplog.text


async def test_no_file_at_all_gives_no_translations(hass: HomeAssistant, tmp_path: Path) -> None:
    """A directory without even an English file gives empty translations."""
    with patch.object(translations, "CUSTOM_TRANSLATIONS_DIR", tmp_path):
        assert await translations.async_load_custom_translations(hass, "de") == {}
