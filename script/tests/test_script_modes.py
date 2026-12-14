"""Tests that every script under script/ can be run by its path, as the documentation calls it."""

import os
from pathlib import Path
import subprocess

import pytest

REPO = Path(__file__).parents[2]
NOT_RUN_BY_PATH = ("script/.lib/", "script/hooks/", "script/tests/")


def _has_shebang(path: Path) -> bool:
    """Return whether the file at path exists in the working tree and starts with #!."""
    try:
        with path.open("rb") as file:
            return file.read(2) == b"#!"
    except FileNotFoundError:
        return False


@pytest.mark.unit
def test_every_script_is_executable() -> None:
    """Git records the executable bit for each script with a shebang, so a fresh checkout can run it.

    Symlinks and submodules carry no mode of their own, and a file a sparse checkout leaves out has nothing to read.
    """
    listing = subprocess.run(
        ["git", "ls-files", "-z", "--stage", "--", "script"], cwd=REPO, capture_output=True, check=True
    ).stdout
    entries = (os.fsdecode(entry).split("\t", 1) for entry in listing.split(b"\0") if entry)
    not_executable = [
        path
        for meta, path in entries
        if meta.split()[0] == "100644" and not path.startswith(NOT_RUN_BY_PATH) and _has_shebang(REPO / path)
    ]

    assert not_executable == []
