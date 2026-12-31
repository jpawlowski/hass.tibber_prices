"""Tests for the step of the lint workflow that skips what the merged pull request already tested."""

import os
from pathlib import Path
import subprocess

import pytest
import yaml

REPO = Path(__file__).parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "lint.yml"
GH = """#!/usr/bin/env bash
[[ $2 != *"${FAILS}"* ]] || { echo '{"message":"Not Found"}'; exit 1; }
case $2 in
*/commits/*/pulls) echo "${PR}" ;;
*/pulls/7) echo headsha ;;
*/git/commits/headsha) echo "${TREE}" ;;
*/commits/headsha/check-runs*) echo "${PASSED}" ;;
*) exit 1 ;;
esac
"""

# Without TEMPLATE_SYNC_TARGET_PAT a derived repository gets this test long before the workflow it describes.
pytestmark = pytest.mark.skipif(
    not (REPO / "initialize.sh").is_file(), reason="only the blueprint maintains the workflow"
)


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


def _skips(
    tmp_path: Path, system_path: str, *, tree: str = "", pr: str = "7", passed: str = "1", fails: str = "nothing"
) -> bool:
    """Run the step in a repository whose remote cannot be reached, and tell whether it skips the rest of the job."""
    steps = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["lint"]["steps"]
    script = next(step["run"] for step in steps if step.get("id") == "tested")

    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "--quiet")
    _git(repo, "remote", "add", "origin", str(tmp_path / "unreachable"))
    _git(repo, "-c", "user.name=a", "-c", "user.email=a@example.com", "commit", "--quiet", "--allow-empty", "-m", "a")
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "gh").write_text(GH, encoding="utf-8")
    (fake / "gh").chmod(0o755)
    output = tmp_path / "output"
    output.touch()

    result = subprocess.run(
        ["bash", "-e", "-c", script],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        env={
            "PATH": f"{fake}{os.pathsep}{system_path}",
            "SHA": _git(repo, "rev-parse", "HEAD"),
            "PR": pr,
            "TREE": tree or _git(repo, "rev-parse", "HEAD^{tree}"),
            "PASSED": passed,
            "FAILS": fails,
            "GITHUB_REPOSITORY": "me/mine",
            "GITHUB_OUTPUT": str(output),
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
        },
    )

    assert result.returncode == 0, result.stderr
    return output.read_text(encoding="utf-8") == "done=true\n"


def test_the_tree_the_pull_request_tested_is_skipped_without_the_remote(tmp_path: Path, system_path: str) -> None:
    """The checkout keeps no credentials, so on a private repository git cannot reach the remote."""
    assert _skips(tmp_path, system_path)


@pytest.mark.parametrize("case", [{"tree": "other"}, {"passed": "0"}, {"pr": ""}])
def test_anything_untested_runs(tmp_path: Path, system_path: str, case: dict[str, str]) -> None:
    """Another tree, a pull request that never passed, and a push without one all run the whole job."""
    assert not _skips(tmp_path, system_path, **case)


@pytest.mark.parametrize("fails", ["/pulls", "/pulls/7", "/git/commits/", "/check-runs"])
def test_a_failed_lookup_runs_everything(tmp_path: Path, system_path: str, fails: str) -> None:
    """An API error must neither fail the job nor skip the checks."""
    assert not _skips(tmp_path, system_path, fails=fails)
