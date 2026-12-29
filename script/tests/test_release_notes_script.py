"""Tests for script/release-notes, which picks the commits the rewritten notes cover."""

import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).parents[2]
PR_BODY = """:robot: I have created a release *beep* *boop*
---


## [{version}](https://github.com/owner/repo/compare/v1.1.0-beta.1...v{version}) (2026-12-29)

---
This PR was generated with [Release Please](https://github.com/googleapis/release-please).
"""


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=Dev", "-c", "user.email=dev@example.com", *args], cwd=repo, check=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """An integration with a final release, a beta after it and one commit since."""
    repo = tmp_path / "repo"
    shutil.copytree(ROOT / "script", repo / "script", ignore=shutil.ignore_patterns("tests", "hooks", "__pycache__"))
    shutil.copy(ROOT / "release-please-config.json", repo)
    manifest = repo / "custom_components" / "demo" / "manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"domain": "demo", "name": "Demo", "version": "1.1.0-beta.1"}), encoding="utf-8")
    _git(repo, "init", "--quiet")
    _git(repo, "add", ".")
    for subject, tag in (
        ("feat: first release", "v1.0.0"),
        ("feat: shipped in the beta", "v1.1.0-beta.1"),
        ("chore: after the beta", None),
    ):
        _git(repo, "commit", "--quiet", "--allow-empty", "-m", subject)
        if tag:
            _git(repo, "tag", tag)
    return repo


def _prompt(repo: Path, gh: str) -> tuple[str, str]:
    """Run --prompt with ``gh`` as the GitHub CLI, and return the prompt and what the script logged."""
    stub = repo.parent / "bin" / "gh"
    stub.parent.mkdir()
    stub.write_text(f"#!/bin/sh\n{gh}\n", encoding="utf-8")
    stub.chmod(0o755)
    result = subprocess.run(
        ["bash", "script/release-notes", "--prompt"],
        cwd=repo,
        env={**os.environ, "PATH": f"{stub.parent}:{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        check=True,
    )
    return Path(result.stdout.strip()).read_text(encoding="utf-8"), result.stderr


@pytest.mark.parametrize(("version", "covers_the_beta"), [("1.1.0", True), ("1.1.0-beta.2", False)])
def test_the_prompt_starts_at_the_last_final_release_for_a_final_version(
    repo: Path, version: str, covers_the_beta: bool
) -> None:
    """release-please reaches back to the last beta only, so its own notes miss what the betas shipped."""
    pull_requests = repo.parent / "pull-requests.json"
    pull_requests.write_text(json.dumps([{"number": 7, "body": PR_BODY.format(version=version)}]), encoding="utf-8")

    prompt, log = _prompt(repo, f'[ "$1" = auth ] || cat "{pull_requests}"')

    assert "chore: after the beta" in prompt
    assert ("feat: shipped in the beta" in prompt) is covers_the_beta
    assert "feat: first release" not in prompt
    assert "planned version is unknown" not in log


@pytest.mark.parametrize(
    ("gh", "reason"),
    [
        ("exit 1", "not authenticated"),
        ('[ "$1" = auth ]', "Could not list the pull requests"),
        ('[ "$1" = auth ] || echo "[]"', "No open release-please PR found"),
    ],
    ids=["signed out", "unreachable", "no pull request"],
)
def test_notes_that_start_at_a_beta_for_want_of_a_version_say_so(repo: Path, gh: str, reason: str) -> None:
    """A final release would silently miss what the betas shipped."""
    _, log = _prompt(repo, gh)

    assert reason in log
    assert "planned version is unknown, so the notes start at the pre-release v1.1.0-beta.1" in log


def test_notes_that_start_at_a_final_release_need_no_warning(repo: Path) -> None:
    """Without a pre-release in between, the last tag is the right start for any version."""
    _git(repo, "tag", "--delete", "v1.1.0-beta.1")

    prompt, log = _prompt(repo, "exit 1")

    assert "feat: shipped in the beta" in prompt
    assert "planned version is unknown" not in log
