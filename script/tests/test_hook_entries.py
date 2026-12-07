"""Tests for the hook commands in .pre-commit-config.yaml that have to find a tool mise pins."""

import os
from pathlib import Path
import shlex
import shutil
import subprocess

import pytest
import yaml

CONFIG = Path(__file__).parents[2] / ".pre-commit-config.yaml"
HOOKS = ["shellcheck", "shfmt"]


def _entry(hook_id: str) -> list[str]:
    """Return the hook's entry command, as prek would invoke it."""
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    for repository in config["repos"]:
        for hook in repository["hooks"]:
            if hook["id"] == hook_id:
                return shlex.split(hook["entry"])
    pytest.fail(f"no hook {hook_id} in {CONFIG.name}")


def _bare_path(tmp_path: Path) -> Path:
    """A PATH directory holding bash and nothing else.

    The `system_path` fixture ends in /usr/bin and /bin, and a GitHub runner has shellcheck there — which turned
    these tests into a test of the real tool and let a broken fallback pass locally, where shellcheck exists only
    inside mise's installs. The hook commands need no binary but bash, so this directory holds just that.
    """
    folder = tmp_path / "bare"
    folder.mkdir(exist_ok=True)
    bash = shutil.which("bash")
    assert bash is not None
    link = folder / "bash"
    if not link.exists():
        link.symlink_to(bash)
    return folder


def _stub_mise(tmp_path: Path, log: Path, *, succeed: bool) -> Path:
    """A PATH directory holding a mise whose `exec --` records the tool it was asked for and runs nothing."""
    folder = tmp_path / "stub"
    folder.mkdir(exist_ok=True)
    binary = folder / "mise"
    binary.write_text(
        f'#!/usr/bin/env bash\necho "$*" >>"{log}"\nexit {0 if succeed else 1}\n',
        encoding="utf-8",
    )
    binary.chmod(0o755)
    return folder


def _run(entry: list[str], target: Path, *directories: Path) -> subprocess.CompletedProcess[str]:
    """Run the hook command over one file, with PATH built from the given directories only."""
    return subprocess.run(
        [*entry, str(target)],
        cwd=target.parent,
        capture_output=True,
        text=True,
        env={**os.environ, "PATH": os.pathsep.join(str(directory) for directory in directories)},
        check=False,
    )


@pytest.fixture
def sample(tmp_path: Path) -> Path:
    """A shell script for the hook to be pointed at."""
    script = tmp_path / "sample"
    script.write_text("#!/usr/bin/env bash\necho hello\n", encoding="utf-8")
    return script


@pytest.mark.unit
@pytest.mark.parametrize("hook_id", HOOKS)
def test_tool_is_reached_through_mise_when_not_on_path(hook_id: str, tmp_path: Path, sample: Path) -> None:
    """Mise pins both tools, and a hook inherits no `mise env` — so it has to ask mise for them.

    The dev container puts mise's shims on PATH through remoteEnv, which hides this: a cloud session or a plain
    checkout has mise but no shims, and a bare `shellcheck -x` then fails the commit with "No such file or directory"
    while script/shell-check passes.
    """
    log = tmp_path / "mise.calls"

    result = _run(_entry(hook_id), sample, _stub_mise(tmp_path, log, succeed=True), _bare_path(tmp_path))

    assert result.returncode == 0, result.stdout + result.stderr
    assert log.exists(), f"{hook_id} did not ask mise for it"
    assert f"exec -- {hook_id}" in log.read_text(encoding="utf-8")


@pytest.mark.unit
@pytest.mark.parametrize("hook_id", HOOKS)
def test_missing_toolchain_skips_instead_of_failing_the_commit(hook_id: str, tmp_path: Path, sample: Path) -> None:
    """With neither the tool nor mise available, the hook reports a skip and lets the commit through.

    Every other hook in the file degrades this way, and the push gate and CI still run the full checks.
    """
    result = _run(_entry(hook_id), sample, _bare_path(tmp_path))

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Skipping" in result.stdout + result.stderr


@pytest.mark.unit
@pytest.mark.parametrize("hook_id", HOOKS)
def test_a_finding_still_fails_the_commit(hook_id: str, tmp_path: Path, sample: Path) -> None:
    """A tool reached through mise that reports a problem must still stop the commit.

    Both halves are asserted: that mise was the one asked, and that its exit code survived. Checking only the exit
    code would also pass when the tool was never found at all, which is the bug this file exists for.
    """
    log = tmp_path / "mise.calls"

    result = _run(_entry(hook_id), sample, _stub_mise(tmp_path, log, succeed=False), _bare_path(tmp_path))

    assert log.exists(), f"{hook_id} did not ask mise for it"
    assert result.returncode != 0, "a failing tool must not be swallowed"
