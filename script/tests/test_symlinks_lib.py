"""Tests for script/.lib/symlinks.sh, which finds links a checkout holds as plain files."""

from collections.abc import Callable
from pathlib import Path
import subprocess

import pytest

LIBRARY = Path(__file__).parents[1] / ".lib" / "symlinks.sh"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True)


def _report(repo: Path, system_path: str) -> str:
    result = subprocess.run(
        ["bash", "-c", f'set -euo pipefail; source "{LIBRARY}"; report_missing_symlinks'],
        cwd=repo,
        capture_output=True,
        text=True,
        env={"HOME": str(repo), "PATH": system_path, "GIT_CONFIG_NOSYSTEM": "1"},
        check=True,
        timeout=30,
    )
    return result.stdout


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """An empty git repository."""
    _git(tmp_path, "init", "--quiet")
    return tmp_path


@pytest.mark.unit
def test_a_link_held_as_a_plain_file_is_named_with_its_repair(
    repository: Path, system_path: str, record_as_link: Callable[[Path, str], None]
) -> None:
    """The index still says link, which is how any link is found, one a project added included."""
    (repository / "own-link").write_text("target", encoding="utf-8")
    record_as_link(repository, "own-link")

    assert "rm own-link && git --literal-pathspecs checkout -- own-link" in _report(repository, system_path)


@pytest.mark.unit
def test_real_links_and_ordinary_files_are_not_reported(repository: Path, system_path: str) -> None:
    """A normal checkout produces no output."""
    (repository / "file").write_text("content", encoding="utf-8")
    (repository / "link").symlink_to("file")
    _git(repository, "add", "file", "link")

    assert _report(repository, system_path) == ""


@pytest.mark.unit
def test_a_link_replaced_with_other_content_is_left_alone(
    repository: Path, system_path: str, record_as_link: Callable[[Path, str], None]
) -> None:
    """The repair deletes what it names, so a file somebody wrote there is not a placeholder."""
    (repository / "own-link").write_text("target", encoding="utf-8")
    record_as_link(repository, "own-link")
    (repository / "own-link").write_text("my own notes", encoding="utf-8")

    assert _report(repository, system_path) == ""


@pytest.mark.unit
def test_the_repair_restores_a_path_with_a_space_and_an_umlaut(
    repository: Path, system_path: str, record_as_link: Callable[[Path, str], None]
) -> None:
    """A project names its own links, and the repair is meant to be pasted, however the locale quotes them."""
    name = "my n\u00f6tes"
    (repository / name).write_text("target", encoding="utf-8")
    record_as_link(repository, name)

    repair = _report(repository, system_path).split("first): ", 1)[1]
    subprocess.run(
        ["bash", "-c", repair],
        cwd=repository,
        env={"HOME": str(repository), "PATH": system_path, "GIT_CONFIG_NOSYSTEM": "1"},
        check=True,
    )

    assert (repository / name).is_symlink()


@pytest.mark.unit
def test_the_repair_leaves_a_file_the_name_would_match_as_a_pattern(
    repository: Path, system_path: str, record_as_link: Callable[[Path, str], None]
) -> None:
    """Git reads brackets in a path as a pattern, which would restore a neighbour and drop its changes."""
    (repository / "notes1").write_text("committed", encoding="utf-8")
    _git(repository, "add", "notes1")
    (repository / "notes1").write_text("unstaged work", encoding="utf-8")
    (repository / "notes[1]").write_text("target", encoding="utf-8")
    record_as_link(repository, "notes[1]")

    repair = _report(repository, system_path).split("first): ", 1)[1]
    subprocess.run(
        ["bash", "-c", repair],
        cwd=repository,
        env={"HOME": str(repository), "PATH": system_path, "GIT_CONFIG_NOSYSTEM": "1"},
        check=True,
    )

    assert (repository / "notes[1]").is_symlink()
    assert (repository / "notes1").read_text(encoding="utf-8") == "unstaged work"
