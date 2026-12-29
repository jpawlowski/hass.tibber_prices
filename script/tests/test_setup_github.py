"""Tests for script/setup/github, which applies the repository's GitHub settings and rulesets."""

import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any

import pytest

SCRIPT_DIR = Path(__file__).parents[1]
ROOT = SCRIPT_DIR.parent

TOPIC = "built-on-ha-integration-blueprint"

# A gh that records every write and answers the few reads the script makes.
FAKE_GH = """#!/usr/bin/env bash
case "$1 $2" in
"auth status") exit 0 ;;
"repo view") echo owner/repo; exit 0 ;;
esac
if [[ $1 == api && $2 != -X ]]; then
    case "$2" in
    repos/owner/repo) echo "{\\"private\\": $PRIVATE, \\"topics\\": $TOPICS}" ;;
    repos/owner/repo/rulesets)
        [[ -z $RULESETS_ERROR ]] || { echo "{\\"message\\": \\"$RULESETS_ERROR\\"}"; exit 1; }
        echo "${EXISTING:-[]}"
        ;;
    repos/owner/repo/issues*) [[ $RENOVATE == yes ]] && echo 1 || echo 0 ;;
    */contents/.github/workflows/codeql.yml) [[ $CODEQL == yes ]] || exit 1 ;;
    esac
    exit 0
fi
if [[ $PRIVATE == true && $* == *fork-pr-contributor-approval* ]]; then
    echo "gh: Fork PR approval is not allowed for private repositories. (HTTP 422)" >&2
    exit 1
fi
echo "$* $(cat 2>/dev/null)" >>"$CALLS"
"""


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """A repository with the setup script, its library, a ruleset and a Dependabot config."""
    repo = tmp_path / "repository"
    (repo / "script" / "setup").mkdir(parents=True)
    (repo / "script" / ".lib").mkdir()
    shutil.copy(SCRIPT_DIR / "setup" / "github", repo / "script" / "setup" / "github")
    shutil.copy(SCRIPT_DIR / ".lib" / "output.sh", repo / "script" / ".lib" / "output.sh")
    (repo / ".github" / "rulesets").mkdir(parents=True)
    shutil.copy(ROOT / ".github" / "rulesets" / "main.json", repo / ".github" / "rulesets" / "main.json")
    (repo / ".github" / "dependabot.yml").write_text("version: 2\n", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(FAKE_GH, encoding="utf-8")
    (bin_dir / "gh").chmod(0o755)
    return repo


def _run(
    repo: Path,
    *args: str,
    private: bool = False,
    existing: str = "",
    codeql: bool = False,
    renovate: bool = False,
    topics: str = "[]",
    rulesets_error: str = "",
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    calls = repo.parent / "calls"
    env = {
        **os.environ,
        "PATH": f"{repo.parent / 'bin'}:{os.environ['PATH']}",
        "CALLS": str(calls),
        "PRIVATE": "true" if private else "false",
        "EXISTING": existing,
        "CODEQL": "yes" if codeql else "no",
        "RENOVATE": "yes" if renovate else "no",
        "TOPICS": topics,
        "RULESETS_ERROR": rulesets_error,
    }
    result = subprocess.run(
        ["bash", "script/setup/github", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        env=env,
        stdin=subprocess.DEVNULL,
        check=False,
    )
    return result, calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []


def _setup(repo: Path, *args: str, **options: Any) -> tuple[list[str], str]:
    result, calls = _run(repo, *args, **options)
    assert result.returncode == 0, result.stdout + result.stderr
    return calls, result.stdout


def _topic_writes(calls: list[str]) -> list[list[str]]:
    return [json.loads(call.split("--input - ", 1)[1])["names"] for call in calls if "repos/owner/repo/topics" in call]


@pytest.mark.unit
def test_dry_run_changes_nothing(repository: Path) -> None:
    """--dry-run makes no write call."""
    assert _setup(repository, "--dry-run")[0] == []


@pytest.mark.unit
def test_public_repository_gets_the_free_security_features(repository: Path) -> None:
    """A public repository gets secret scanning, push protection, alerts and the ruleset."""
    calls, _ = _setup(repository)

    patch = next(call for call in calls if call.startswith("api -X PATCH repos/owner/repo "))
    body = json.loads(patch.split("--input - ", 1)[1])
    assert body["security_and_analysis"]["secret_scanning_push_protection"] == {"status": "enabled"}
    assert (body["allow_squash_merge"], body["allow_merge_commit"], body["allow_rebase_merge"]) == (True, False, True)
    assert body["squash_merge_commit_title"] == "PR_TITLE"
    assert any("vulnerability-alerts" in call for call in calls)
    assert any("automated-security-fixes" in call for call in calls)
    assert any("fork-pr-contributor-approval" in call and "all_external_contributors" in call for call in calls)
    assert any(call.startswith("api -X POST repos/owner/repo/rulesets ") for call in calls)


@pytest.mark.unit
def test_existing_ruleset_is_updated_by_name(repository: Path) -> None:
    """A ruleset of the same name is replaced in place instead of added a second time."""
    calls, _ = _setup(repository, existing='[{"id": 12, "name": "main"}]')

    assert any(call.startswith("api -X PUT repos/owner/repo/rulesets/12 ") for call in calls)
    assert not any("POST repos/owner/repo/rulesets" in call for call in calls)


@pytest.mark.unit
def test_private_repository_skips_the_paid_features(repository: Path) -> None:
    """Secret scanning and CodeQL cost money on a private repository, so the script leaves them alone."""
    calls, _ = _setup(repository, private=True, codeql=True)

    assert not any("secret_scanning" in call for call in calls)
    assert not any("default-setup" in call for call in calls)


@pytest.mark.unit
def test_private_repository_skips_fork_approval_and_still_gets_the_ruleset(repository: Path) -> None:
    """GitHub refuses the fork approval setting there, which must not keep the ruleset from being created."""
    calls, output = _setup(repository, private=True)

    assert any(call.startswith("api -X POST repos/owner/repo/rulesets ") for call in calls)
    assert "public repositories only" in output
    assert "run script/setup/github again" in output


@pytest.mark.unit
def test_a_dry_run_shows_what_a_private_repository_skips(repository: Path) -> None:
    """--dry-run does not announce a call the real run leaves out."""
    _, output = _setup(repository, "--dry-run", private=True)

    assert "public repositories only" in output
    assert "fork-pr-contributor-approval" not in output


@pytest.mark.unit
@pytest.mark.parametrize("args", [(), ("--dry-run",)])
def test_private_repository_without_rulesets_in_its_plan_skips_them(repository: Path, args: tuple[str, ...]) -> None:
    """GitHub Free has no rulesets on a private repository; the run says so and finishes."""
    error = "Upgrade to GitHub Pro or make this repository public to enable this feature."
    calls, output = _setup(repository, *args, private=True, rulesets_error=error)

    assert not any("rulesets" in call for call in calls)
    assert "would POST" not in output
    assert "stays unprotected" in output


@pytest.mark.unit
@pytest.mark.parametrize(
    ("private", "error"),
    [(True, "Resource not accessible by personal access token"), (False, "Upgrade to GitHub Pro")],
)
def test_any_other_failure_to_read_the_rulesets_stops_the_run(repository: Path, private: bool, error: str) -> None:
    """Only the missing plan is expected; anything else must not pass as success."""
    result, _ = _run(repository, private=private, rulesets_error=error)

    assert result.returncode != 0
    assert "Could not read the rulesets" in result.stderr


@pytest.mark.unit
def test_codeql_default_setup_goes_off_only_with_the_workflow_in_place(repository: Path) -> None:
    """The default setup stays until codeql.yml is on the default branch, so the code is never left unanalysed."""
    assert not any("default-setup" in call for call in _setup(repository)[0])
    (repository.parent / "calls").unlink()
    assert any("default-setup" in call for call in _setup(repository, codeql=True)[0])


@pytest.mark.unit
def test_merge_methods_follow_the_ruleset(repository: Path) -> None:
    """A repository that allows more merge methods in its ruleset gets them in its settings too."""
    ruleset = repository / ".github" / "rulesets" / "main.json"
    rules = json.loads(ruleset.read_text(encoding="utf-8"))
    for rule in rules["rules"]:
        if rule["type"] == "pull_request":
            rule["parameters"]["allowed_merge_methods"] = ["squash", "rebase"]
    ruleset.write_text(json.dumps(rules), encoding="utf-8")

    patch = next(call for call in _setup(repository)[0] if call.startswith("api -X PATCH repos/owner/repo "))
    body = json.loads(patch.split("--input - ", 1)[1])

    assert (body["allow_squash_merge"], body["allow_merge_commit"], body["allow_rebase_merge"]) == (True, False, True)


@pytest.mark.unit
def test_reports_whether_renovate_is_active(repository: Path) -> None:
    """The install hint appears only where Renovate has left no trace yet."""
    assert "Install the Renovate app" in _setup(repository, "--dry-run")[1]
    output = _setup(repository, "--dry-run", renovate=True)[1]
    assert "Renovate is active" in output
    assert "Install the Renovate app" not in output


@pytest.mark.unit
def test_topics_stay_untouched_without_the_flag(repository: Path) -> None:
    """Nobody's repository is listed unasked; the script only says how to do it."""
    calls, output = _setup(repository, topics='["home-assistant"]')

    assert _topic_writes(calls) == []
    assert "--built-on-topic" in output


@pytest.mark.unit
def test_the_flag_adds_the_topic_and_keeps_the_others(repository: Path) -> None:
    """GitHub replaces the whole list, so the existing topics go back in with the new one."""
    calls, output = _setup(repository, "--built-on-topic", topics='["home-assistant", "mqtt"]')

    assert _topic_writes(calls) == [["home-assistant", "mqtt", TOPIC]]
    assert "Optional:" not in output


@pytest.mark.unit
@pytest.mark.parametrize("args", [(), ("--built-on-topic",)])
def test_a_topic_already_set_is_left_alone(repository: Path, args: tuple[str, ...]) -> None:
    """A second run writes nothing and does not offer what is there."""
    calls, output = _setup(repository, *args, topics=json.dumps([TOPIC]))

    assert _topic_writes(calls) == []
    assert "Optional:" not in output


@pytest.mark.unit
def test_a_dry_run_only_names_the_topics_it_would_set(repository: Path) -> None:
    """--dry-run with the flag writes nothing."""
    calls, output = _setup(repository, "--dry-run", "--built-on-topic", topics='["mqtt"]')

    assert calls == []
    assert f'would PUT repos/owner/repo/topics {{"names":["mqtt","{TOPIC}"]}}' in output


@pytest.mark.unit
@pytest.mark.parametrize("topics", ["null", json.dumps([f"topic-{number}" for number in range(20)])])
def test_the_flag_stops_before_any_change_when_it_cannot_keep_the_topics(repository: Path, topics: str) -> None:
    """Missing topics would be overwritten and a twenty-first is refused, so nothing at all is changed."""
    result, calls = _run(repository, "--built-on-topic", topics=topics)

    assert result.returncode != 0
    assert calls == []


@pytest.mark.unit
def test_missing_topics_do_not_stop_a_run_without_the_flag(repository: Path) -> None:
    """The settings do not depend on the topics."""
    calls, _ = _setup(repository, topics="null")

    assert calls


@pytest.mark.unit
def test_the_flag_is_refused_before_initialisation(repository: Path) -> None:
    """The template itself, or a copy not yet initialised, is not an integration built from it."""
    (repository / "initialize.sh").write_text("", encoding="utf-8")

    result, calls = _run(repository, "--built-on-topic")

    assert result.returncode != 0
    assert calls == []
