"""Tests for script/setup/node-packages, which installs the npm packages."""

import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).parents[2]


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """A checkout with the installer, the library it sources and a lock file, but no packages."""
    repo = tmp_path / "repository"
    (repo / "script" / ".lib").mkdir(parents=True)
    (repo / "script" / "setup").mkdir()
    shutil.copy(ROOT / "script" / ".lib" / "output.sh", repo / "script" / ".lib" / "output.sh")
    shutil.copy(ROOT / "script" / "setup" / "node-packages", repo / "script" / "setup" / "node-packages")
    (repo / "package-lock.json").write_text("{}\n", encoding="utf-8")
    return repo


def _run(repo: Path, path: str, *args: str, exit_code: int = 0) -> subprocess.CompletedProcess[str]:
    """Run the installer with an npm that records its call and installs only when it succeeds."""
    folder = repo.parent / "npm-bin"
    folder.mkdir(exist_ok=True)
    (folder / "npm").write_text(
        f'#!/usr/bin/env bash\necho "$*" >>npm.calls\n[[ {exit_code} -eq 0 ]] || exit {exit_code}\n'
        "mkdir -p node_modules && touch node_modules/.package-lock.json\n",
        encoding="utf-8",
    )
    (folder / "npm").chmod(0o755)
    return subprocess.run(
        ["bash", "script/setup/node-packages", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        env={**os.environ, "HOME": str(repo.parent), "PATH": f"{folder}:{path}"},
        check=False,
        timeout=30,
    )


def _status(repo: Path) -> str:
    return (repo / ".local" / "node-packages.status").read_text(encoding="utf-8").strip()


@pytest.mark.unit
@pytest.mark.parametrize("empty_volume", [False, True])
def test_missing_packages_are_installed_once(repository: Path, system_path: str, empty_volume: bool) -> None:
    """The dev container mounts node_modules as a volume, so an empty directory counts as missing too."""
    if empty_volume:
        (repository / "node_modules").mkdir()

    first = _run(repository, system_path, "--if-missing")
    second = _run(repository, system_path, "--if-missing")

    assert first.returncode == second.returncode == 0, first.stderr + second.stderr
    assert (repository / "npm.calls").read_text(encoding="utf-8") == "ci --silent\n"
    assert _status(repository) == "done"


@pytest.mark.unit
def test_without_the_flag_it_always_installs(repository: Path, system_path: str) -> None:
    """Bootstrap runs again after a pull, when the installed packages may be older than the lock file."""
    _run(repository, system_path)
    _run(repository, system_path)

    assert (repository / "npm.calls").read_text(encoding="utf-8") == "ci --silent\n" * 2


@pytest.mark.unit
def test_a_failed_install_is_recorded_and_fails(repository: Path, system_path: str) -> None:
    """Bootstrap stops on it, and whoever waits on the status file sees it."""
    result = _run(repository, system_path, exit_code=7)

    assert result.returncode == 7
    assert _status(repository) == "failed"
