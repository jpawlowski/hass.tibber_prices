"""Tests for script/manual-steps and the workflow that comments its result on the sync pull request."""

import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

REPO = Path(__file__).parents[2]
SCRIPT_DIR = REPO / "script"
STEPS_FILE = ".agents/skills/blueprint-update/references/manual-steps.md"
WORKFLOW = REPO / ".github" / "workflows" / "template-sync-manual-steps.yml"


def _step(step: str, check: str) -> str:
    return f"## `{step}` — 2026-01-01\n\n**Check:** `{check}`\n\nWhat to do.\n\n"


def _project(tmp_path: Path, steps: str, skipped: list[str] | None = None) -> Path:
    project = tmp_path / "project"
    (project / "script" / ".lib").mkdir(parents=True)
    for name in ("manual-steps", ".lib/output.sh", ".lib/manual_steps.py"):
        shutil.copy(SCRIPT_DIR / name, project / "script" / name)
    (project / STEPS_FILE).parent.mkdir(parents=True)
    (project / STEPS_FILE).write_text(f"# Manual steps\n\n{steps}", encoding="utf-8")
    if skipped is not None:
        (project / ".agents" / "blueprint-update.json").write_text(json.dumps({"skipped": skipped}), encoding="utf-8")
    return project


def _run(project: Path, system_path: str, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "script/manual-steps", *args],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": system_path, "HOME": str(project), **env},
    )


def test_names_the_steps_whose_check_fails(tmp_path: Path, system_path: str) -> None:
    """A failing check is open; a passing or declined step is not."""
    steps = _step("is-open", "false") + _step("is-done", "true") + _step("declined", "false")
    project = _project(tmp_path, steps, skipped=["declined"])

    result = _run(project, system_path, "--ids")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["open=is-open", "unchecked="]


def test_ci_leaves_what_needs_github_or_the_tools_unchecked(tmp_path: Path, system_path: str) -> None:
    """With --ci such a check does not run at all, so a negated one cannot pass for want of a token."""
    steps = (
        _step("asks-github", "! gh api repos/x/y && touch ran-gh")
        + _step("needs-tools", "script/markdown-check && touch ran-tools")
        + _step("needs-the-venv", "script/architecture-check >/dev/null && touch ran-venv")
        + _step("missing-command", "no-such-command-here")
    )
    project = _project(tmp_path, steps)

    result = _run(project, system_path, "--ci", "--ids")

    assert result.stdout.splitlines() == [
        "open=",
        "unchecked=asks-github needs-tools needs-the-venv missing-command",
    ]
    assert not (project / "ran-venv").exists()
    assert not (project / "ran-gh").exists()
    assert not (project / "ran-tools").exists()


def test_ci_keeps_tokens_and_command_files_from_the_checks(tmp_path: Path, system_path: str) -> None:
    """A check sees none of the variables a runner uses for credentials or for passing values to later steps."""
    names = ("GH_TOKEN", "GITHUB_TOKEN", "GITHUB_OUTPUT", "GITHUB_ENV", "ACTIONS_RUNTIME_TOKEN", "RUNNER_TEMP")
    check = " && ".join(f'test -z "${name}"' for name in names)
    project = _project(tmp_path, _step("clean-environment", check))

    result = _run(project, system_path, "--ci", "--ids", **dict.fromkeys(names, "set"))

    assert result.stdout.splitlines() == ["open=", "unchecked="]


def test_a_step_without_a_check_fails_loudly(tmp_path: Path, system_path: str) -> None:
    """A malformed entry must not read as nothing to do."""
    project = _project(tmp_path, "## `no-check` — 2026-01-01\n\nWhat to do.\n\n" + _step("next", "true"))

    result = _run(project, system_path)

    assert result.returncode != 0
    assert "no-check has no check" in result.stderr


@pytest.mark.parametrize("heading", ["`Bad_Id` — 2026-01-01", "bare-id — 2026-01-01"])
def test_a_heading_without_a_usable_id_fails_loudly(tmp_path: Path, system_path: str, heading: str) -> None:
    """Such a step would otherwise be dropped and read as done."""
    project = _project(tmp_path, f"## {heading}\n\n**Check:** `false`\n")

    result = _run(project, system_path)

    assert result.returncode != 0
    assert "no step id" in result.stderr


def test_refuses_in_an_uninitialised_copy(tmp_path: Path, system_path: str) -> None:
    """The blueprint itself has no manual steps."""
    project = _project(tmp_path, _step("ran", "touch ran"))
    (project / "initialize.sh").touch()

    result = _run(project, system_path)

    assert result.returncode == 2
    assert not (project / "ran").exists()


def test_every_step_of_the_list_has_a_check(tmp_path: Path, system_path: str) -> None:
    """The real list parses: every heading yields one id and its check."""
    text = (REPO / STEPS_FILE).read_text(encoding="utf-8")
    headings = [line.split("`")[1] for line in text.splitlines() if line.startswith("## ")]
    project = _project(tmp_path, "", skipped=headings)
    (project / STEPS_FILE).write_text(text, encoding="utf-8")

    result = _run(project, system_path, "--ids")

    assert result.returncode == 0, result.stderr
    assert text.count("**Check:** `") == len(headings)


def test_a_repository_without_the_list_has_nothing_open(tmp_path: Path, system_path: str) -> None:
    """Switching the blueprint-update skill off must not fail every sync pull request."""
    project = _project(tmp_path, "")
    (project / STEPS_FILE).unlink()

    result = _run(project, system_path, "--ids")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["open=", "unchecked="]


def _job_script(job: str) -> str:
    """The shell of a job's only run step."""
    block = WORKFLOW.read_text(encoding="utf-8").split(f"\n  {job}:\n")[1].split("        run: |\n")[1]
    lines: list[str] = []
    for line in block.splitlines():
        if line and not line.startswith("          "):
            break
        lines.append(line.removeprefix("          "))
    return "\n".join(lines)


def _comment(
    tmp_path: Path, system_path: str, opened: str, unchecked: str = "", existing: str = ""
) -> tuple[subprocess.CompletedProcess[str], str]:
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "gh").write_text(
        '#!/usr/bin/env bash\nif [[ "$*" == *--paginate* ]]; then echo "${EXISTING}"; else echo "$*" >>calls; fi\n',
        encoding="utf-8",
    )
    (fake / "gh").chmod(0o755)
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", _job_script("comment")],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        env={
            "PATH": f"{fake}{os.pathsep}{system_path}",
            "OPEN": opened,
            "UNCHECKED": unchecked,
            "EXISTING": existing,
            "NUMBER": "7",
            "GITHUB_REPOSITORY": "me/mine",
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
            "RUNNER_TEMP": str(tmp_path),
        },
    )
    calls = tmp_path / "calls"
    return result, calls.read_text(encoding="utf-8") if calls.exists() else ""


# A repository without TEMPLATE_SYNC_TARGET_PAT has the synced tests but not the workflow until it copies it.
needs_workflow = pytest.mark.skipif(not WORKFLOW.is_file(), reason="the workflow is not in this repository")


@needs_workflow
def test_the_check_job_leaves_an_uninitialised_copy_alone(tmp_path: Path, system_path: str) -> None:
    """A copy that still has initialize.sh gets a skipped check, not a failed run."""
    project = _project(tmp_path, _step("ran", "touch ran"))
    (project / "script" / "manual-steps").chmod(0o755)
    (project / "initialize.sh").touch()

    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", _job_script("check")],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": system_path, "HOME": str(project)},
    )

    assert result.returncode == 0, result.stderr
    assert "Nothing to check" in result.stdout


@needs_workflow
def test_the_comment_names_the_open_steps_and_the_skill(tmp_path: Path, system_path: str) -> None:
    """A new comment lists each id and points at blueprint-update."""
    result, calls = _comment(tmp_path, system_path, "side-by-side-instances marketplace-only", "built-on-topic")

    assert result.returncode == 0, result.stderr
    body = (tmp_path / "steps.md").read_text(encoding="utf-8")
    for expected in ("- `side-by-side-instances`", "- `marketplace-only`", "- `built-on-topic`", "blueprint-update"):
        assert expected in body
    assert calls.startswith("pr comment 7")


@needs_workflow
def test_an_earlier_comment_is_updated_not_repeated(tmp_path: Path, system_path: str) -> None:
    """Once the steps are done the same comment says so."""
    result, calls = _comment(tmp_path, system_path, "", existing="42")

    assert result.returncode == 0, result.stderr
    assert "--method PATCH repos/me/mine/issues/comments/42" in calls
    assert "No check fails" in (tmp_path / "steps.md").read_text(encoding="utf-8")


@needs_workflow
def test_nothing_open_means_no_comment(tmp_path: Path, system_path: str) -> None:
    """Unchecked steps alone are not worth a comment on every sync."""
    result, calls = _comment(tmp_path, system_path, "", "built-on-topic")

    assert result.returncode == 0, result.stderr
    assert calls == ""


@needs_workflow
def test_the_comment_job_refuses_anything_but_step_ids(tmp_path: Path, system_path: str) -> None:
    """Whatever the check job's output holds, only ids reach the pull request."""
    result, calls = _comment(tmp_path, system_path, "fine [click](https://example.com)")

    assert result.returncode != 0
    assert calls == ""


@needs_workflow
@pytest.mark.skipif(not WORKFLOW.with_name("template-sync.yml").is_file(), reason="template sync is switched off")
def test_the_workflow_follows_the_sync_workflow_by_its_name() -> None:
    """workflow_run matches on the name, so renaming one side silently stops the comment."""
    sync = WORKFLOW.with_name("template-sync.yml").read_text(encoding="utf-8")
    name = next(line.removeprefix("name: ") for line in sync.splitlines() if line.startswith("name: "))

    assert f'workflows: ["{name}"]' in WORKFLOW.read_text(encoding="utf-8")
