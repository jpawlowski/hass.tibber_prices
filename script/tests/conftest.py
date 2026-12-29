"""Fixtures shared by the tests of the scripts under script/."""

from collections.abc import Callable, Iterator
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).parents[2]


@pytest.fixture(scope="session", autouse=True)
def isolated_git_config(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Hide the global and system git configuration, whose hooks path or signing would change what the tests see.

    A test that passes its own env to a script sets GIT_CONFIG_NOSYSTEM and a HOME of its own there.
    """
    config = tmp_path_factory.mktemp("git") / "config"
    # Some tests list this checkout's files, and a dev container can mount it with another owner.
    config.write_text(f'[safe]\n\tdirectory = "{ROOT}"\n', encoding="utf-8")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("GIT_CONFIG_GLOBAL", str(config))
        patch.setenv("GIT_CONFIG_NOSYSTEM", "1")
        yield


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
