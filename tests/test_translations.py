"""No language file keeps a key en.json does not have."""

import json
from pathlib import Path
from typing import Any

import pytest

from custom_components.tibber_prices.const import DOMAIN
from homeassistant.helpers.translation import recursive_flatten

TRANSLATIONS = Path(__file__).parent.parent / "custom_components" / DOMAIN / "translations"


def _key_paths(path: Path) -> set[str]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return set(recursive_flatten("", data))


@pytest.mark.unit
def test_language_files_keep_no_stale_keys() -> None:
    """A language file has no key en.json lacks; a key it lacks falls back to English."""
    reference = _key_paths(TRANSLATIONS / "en.json")

    stale = {
        path.name: sorted(extra)
        for path in sorted(TRANSLATIONS.glob("*.json"))
        if (extra := _key_paths(path) - reference)
    }

    assert not stale, json.dumps(stale, indent=2)
