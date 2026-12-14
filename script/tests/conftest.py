"""Fixtures shared by the tests of the scripts under script/."""

from collections.abc import Callable
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


@pytest.fixture(scope="session")
def system_path(tmp_path_factory: pytest.TempPathFactory) -> str:
    """A minimal PATH with the bash and python3 the tests run with, not the bash 3.2 and python 3.9 of a Mac."""
    bash = shutil.which("bash")
    assert bash is not None
    folder: Path = tmp_path_factory.mktemp("interpreters")
    (folder / "bash").symlink_to(bash)
    (folder / "python3").symlink_to(sys.executable)
    return f"{folder}:/usr/bin:/bin"


@pytest.fixture
def record_as_link() -> Callable[[Path, str], None]:
    """Stage a plain file as a symlink, which is what a checkout without symlink support holds."""

    def record(repo: Path, name: str) -> None:
        blob = subprocess.run(
            ["git", "hash-object", "-w", name], cwd=repo, capture_output=True, text=True, check=True
        ).stdout.strip()
        subprocess.run(["git", "update-index", "--add", "--cacheinfo", f"120000,{blob},{name}"], cwd=repo, check=True)

    return record
