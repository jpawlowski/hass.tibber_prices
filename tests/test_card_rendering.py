"""The dashboard cards render both price sources without an exception or a missing value in their texts."""

from pathlib import Path
import shutil
import subprocess

import pytest

SCRIPT = Path(__file__).parent / "frontend" / "render-cards.mjs"
CARDS = Path(__file__).parent.parent / "custom_components" / "tibber_prices" / "frontend" / "cards"
OUTDATED = Path(__file__).parent / "frontend" / "outdated-editor.mjs"


@pytest.mark.integration
@pytest.mark.parametrize(
    "case",
    [
        "normal",
        "negative",
        "constant",
        "zero",
        "gaps",
        "today_missing",
    ],
)
def test_the_cards_render(case: str) -> None:
    """Run every card against a fake `hass`; the script says which card failed where."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    result = subprocess.run(
        [node, str(SCRIPT), str(CARDS), case], capture_output=True, text=True, check=False, timeout=120
    )

    assert result.returncode == 0, result.stderr or result.stdout


@pytest.mark.integration
@pytest.mark.parametrize("mode", ["import", "register"])
def test_an_editor_that_cannot_load_says_what_helps(tmp_path: Path, mode: str) -> None:
    """Editors of a new version beside old modules, as on a page left open while the files changed."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    cards = shutil.copytree(CARDS, tmp_path / "cards")
    editors = cards / "editors.js"
    if mode == "import":
        editors.write_text(f'import {{ addedLater }} from "./now-card.js";\n{editors.read_text()}')
    else:
        source = editors.read_text()
        start = "export function registerEditors() {"
        assert start in source
        once = f"{start}\n  if (!globalThis.failed) {{ globalThis.failed = true; throw new Error('boom'); }}"
        editors.write_text(source.replace(start, once))
    result = subprocess.run(
        [node, str(OUTDATED), str(cards), mode], capture_output=True, text=True, check=False, timeout=60
    )

    assert result.returncode == 0, result.stderr or result.stdout
