"""Tests for loading the integration's translation files into the cache."""

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest

from custom_components.tibber_prices import const
from homeassistant.core import HomeAssistant


@pytest.fixture(autouse=True)
def empty_caches() -> Iterator[None]:
    """Start every test with empty translation caches and restore them afterwards."""
    with (
        patch.dict(const._TRANSLATIONS_CACHE, clear=True),  # noqa: SLF001 - The cache has no public reset.
        patch.dict(const._STANDARD_TRANSLATIONS_CACHE, clear=True),  # noqa: SLF001 - The cache has no public reset.
    ):
        yield


async def test_files_are_read_in_the_executor(hass: HomeAssistant) -> None:
    """The file check and read run in an executor job once per language, then come from the cache."""
    with patch.object(hass, "async_add_executor_job", wraps=hass.async_add_executor_job) as executor:
        custom = await const.async_load_translations(hass, "de")
        standard = await const.async_load_standard_translations(hass, "de")
        await const.async_load_translations(hass, "de")

    assert executor.call_count == 2
    assert custom
    assert standard
    assert const.get_custom_translation(["time_units"], "de") == custom["time_units"]


async def test_an_unknown_language_falls_back_to_english(hass: HomeAssistant, tmp_path: Path) -> None:
    """A language without its own file reads the English one."""
    (tmp_path / "en.json").write_text('{"greeting": "hello"}', encoding="utf-8")

    with patch.object(const, "CUSTOM_TRANSLATIONS_DIR", tmp_path):
        assert await const.async_load_translations(hass, "xx") == {"greeting": "hello"}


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
    """A broken file is logged and leaves the language without translations."""
    (tmp_path / "en.json").write_bytes(content)

    with patch.object(const, "TRANSLATIONS_DIR", tmp_path):
        assert await const.async_load_standard_translations(hass, "en") == {}
    assert message in caplog.text


async def test_no_file_at_all_gives_no_translations(hass: HomeAssistant, tmp_path: Path) -> None:
    """A directory without even an English file gives empty translations."""
    with patch.object(const, "CUSTOM_TRANSLATIONS_DIR", tmp_path):
        assert await const.async_load_translations(hass, "de") == {}
