"""Tests that every script under script/ can be run by its path, as the documentation calls it."""

from pathlib import Path
import subprocess

import pytest

REPO = Path(__file__).parents[2]
NOT_RUN_BY_PATH = ("script/.lib/", "script/hooks/", "script/tests/")


@pytest.mark.unit
def test_every_script_is_executable() -> None:
    """Git records the executable bit for each script with a shebang, so a fresh checkout can run it."""
    listing = subprocess.run(
        ["git", "ls-files", "--stage", "--", "script"], cwd=REPO, capture_output=True, text=True, check=True
    ).stdout
    not_executable = [
        path
        for mode, path in (line.split(maxsplit=3)[::3] for line in listing.splitlines())
        if not path.startswith(NOT_RUN_BY_PATH) and (REPO / path).read_bytes().startswith(b"#!") and mode != "100755"
    ]

    assert not_executable == []
