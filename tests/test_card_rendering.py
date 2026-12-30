"""The dashboard cards render both price sources without an exception or a missing value in their texts."""

from pathlib import Path
import shutil
import subprocess

import pytest

SCRIPT = Path(__file__).parent / "frontend" / "render-cards.mjs"
CARDS = Path(__file__).parent.parent / "custom_components" / "tibber_prices" / "frontend" / "cards"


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
