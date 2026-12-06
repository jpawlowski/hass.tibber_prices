"""Fixtures shared by the tests of the scripts under script/."""

from pathlib import Path
import shutil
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
