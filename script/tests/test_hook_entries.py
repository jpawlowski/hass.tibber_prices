"""Tests for the hook commands in .pre-commit-config.yaml that have to find the project's own tool."""

import os
from pathlib import Path
import shlex
import shutil
import subprocess

import pytest
import yaml

CONFIG = Path(__file__).parents[2] / ".pre-commit-config.yaml"
LIBRARY = CONFIG.parent / "script" / ".lib" / "hook_tool.sh"
HOOKS = ["shellcheck", "shfmt"]
VENV_HOOKS = [
    ("ruff-format", "ruff"),
    ("ruff", "ruff"),
    ("yamllint", "yamllint"),
    ("zizmor", "zizmor"),
    ("codespell", "codespell"),
]


def _entry(hook_id: str) -> list[str]:
    """Return the hook's entry command, as prek would invoke it."""
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    for repository in config["repos"]:
        for hook in repository["hooks"]:
            if hook["id"] == hook_id:
                return shlex.split(hook["entry"])
    pytest.fail(f"no hook {hook_id} in {CONFIG.name}")


def _bare_path(tmp_path: Path) -> Path:
    """A PATH directory holding bash and readlink, and nothing else.

    The `system_path` fixture ends in /usr/bin and /bin, and a GitHub runner has shellcheck there — which turned
    these tests into a test of the real tool and let a broken fallback pass locally, where shellcheck exists only
    inside mise's installs. The hook commands need no other binary.
    """
    folder = tmp_path / "bare"
    folder.mkdir(exist_ok=True)
    for name in ("bash", "readlink"):
        binary = shutil.which(name)
        assert binary is not None
        if not (folder / name).exists():
            (folder / name).symlink_to(binary)
    return folder


def _stub_mise(tmp_path: Path, log: Path, *, succeed: bool) -> Path:
    """A PATH directory holding a mise that records its calls; one that succeeds also resolves every tool.

    What `mise which` prints records itself as "pinned <tool>" and succeeds.
    """
    folder = tmp_path / "stub"
    folder.mkdir(exist_ok=True)
    pinned = tmp_path / "pinned"
    for tool in HOOKS:
        _tool(pinned, tool, log, f"pinned {tool}")
    answer = f'[[ $1 != which ]] || echo "{pinned}/$2"' if succeed else "exit 1"
    binary = folder / "mise"
    binary.write_text(f'#!/usr/bin/env bash\necho "$*" >>"{log}"\n{answer}\n', encoding="utf-8")
    binary.chmod(0o755)
    return folder


def _run(entry: list[str], target: Path, *directories: Path) -> subprocess.CompletedProcess[str]:
    """Run the hook command over one file, with PATH built from the given directories only."""
    return subprocess.run(
        [*entry, str(target)],
        cwd=target.parent,
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "HOME": str(target.parent / "home"),
            "PATH": os.pathsep.join(str(directory) for directory in directories),
        },
        check=False,
    )


@pytest.fixture
def sample(tmp_path: Path) -> Path:
    """A shell script for the hook to be pointed at, in a checkout with the library the hook commands source."""
    (tmp_path / "script" / ".lib").mkdir(parents=True)
    shutil.copy(LIBRARY, tmp_path / "script" / ".lib")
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
    assert log.read_text(encoding="utf-8").splitlines() == [f"which {hook_id}", f"pinned {hook_id}"]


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


def _tool(folder: Path, name: str, log: Path, label: str, exit_code: int = 0) -> Path:
    """An executable that records which copy of the tool ran."""
    folder.mkdir(parents=True, exist_ok=True)
    binary = folder / name
    binary.write_text(f'#!/usr/bin/env bash\necho "{label}" >>"{log}"\nexit {exit_code}\n', encoding="utf-8")
    binary.chmod(0o755)
    return folder


@pytest.mark.unit
@pytest.mark.parametrize(("hook_id", "tool"), VENV_HOOKS)
def test_the_project_environment_comes_before_path(hook_id: str, tool: str, tmp_path: Path, sample: Path) -> None:
    """A mise shim without a version, or any other release on PATH, must not stand in for the project's own tool."""
    log = tmp_path / "ran"
    _tool(tmp_path / ".local" / "ha-venv" / "bin", tool, log, "project")
    elsewhere = _tool(tmp_path / "elsewhere", tool, log, "path", exit_code=1)

    result = _run(_entry(hook_id), sample, elsewhere, _bare_path(tmp_path))

    assert result.returncode == 0, result.stdout + result.stderr
    assert log.read_text(encoding="utf-8") == "project\n"


@pytest.mark.unit
@pytest.mark.parametrize(("hook_id", "tool"), VENV_HOOKS)
def test_path_is_used_without_a_project_environment(hook_id: str, tool: str, tmp_path: Path, sample: Path) -> None:
    """CI and a developer without the venv may have the tool on PATH; its findings still fail the commit."""
    log = tmp_path / "ran"
    elsewhere = _tool(tmp_path / "elsewhere", tool, log, "path", exit_code=1)

    result = _run(_entry(hook_id), sample, elsewhere, _bare_path(tmp_path))

    assert log.read_text(encoding="utf-8") == "path\n"
    assert result.returncode != 0


@pytest.mark.unit
@pytest.mark.parametrize(("hook_id", "tool"), VENV_HOOKS)
def test_a_missing_environment_skips_instead_of_failing_the_commit(
    hook_id: str, tool: str, tmp_path: Path, sample: Path
) -> None:
    """Without the tool anywhere the hook says so and lets the commit through."""
    result = _run(_entry(hook_id), sample, _bare_path(tmp_path))

    assert result.returncode == 0, result.stdout + result.stderr
    assert f"Skipping {tool}" in result.stdout


@pytest.mark.unit
@pytest.mark.parametrize(("hook_id", "tool"), [*VENV_HOOKS, *((hook, hook) for hook in HOOKS)])
def test_a_shim_mise_has_no_version_for_does_not_count_as_the_tool(
    hook_id: str, tool: str, tmp_path: Path, sample: Path
) -> None:
    """Mise leaves a shim for every tool any project uses; here it only fails with "No version is set for shim"."""
    log = tmp_path / "mise.calls"
    stub = _stub_mise(tmp_path, log, succeed=False)
    shims = tmp_path / "mise" / "shims"
    shims.mkdir(parents=True)
    (shims / tool).symlink_to(stub / "mise")

    result = _run(_entry(hook_id), sample, shims, stub, _bare_path(tmp_path))

    calls = [line.split()[0] for line in log.read_text(encoding="utf-8").splitlines()]
    assert calls == (["which", "exec"] if hook_id in HOOKS else ["which"]), "the shim ran"
    assert (result.returncode == 0) == (hook_id not in HOOKS), result.stdout + result.stderr


@pytest.mark.unit
@pytest.mark.parametrize("located", [True, False], ids=["another-install", "not-on-path"])
def test_a_shim_of_a_mise_the_hook_does_not_use_is_still_a_shim(tmp_path: Path, sample: Path, located: bool) -> None:
    """A second mise from script/setup/toolchain can come first, or the shims be on PATH without any mise."""
    log = tmp_path / "ran"
    other = _tool(tmp_path / "other", "mise", log, "shim", exit_code=1)
    shims = tmp_path / "shims"
    shims.mkdir()
    (shims / "yamllint").symlink_to(other / "mise")
    used = [_stub_mise(tmp_path, tmp_path / "mise.calls", succeed=False)] if located else []

    result = _run(_entry("yamllint"), sample, shims, *used, _bare_path(tmp_path))

    assert result.returncode == 0, result.stdout + result.stderr
    assert not log.exists(), "the shim ran"


@pytest.mark.unit
def test_a_shim_of_another_version_manager_is_the_tool(tmp_path: Path, sample: Path) -> None:
    """The shims of pyenv and asdf run what they stand for, so skipping them would drop the check."""
    log = tmp_path / "ran"
    shims = _tool(tmp_path / ".pyenv" / "shims", "yamllint", log, "pyenv", exit_code=1)
    mise = _stub_mise(tmp_path, tmp_path / "mise.calls", succeed=False)

    result = _run(_entry("yamllint"), sample, shims, mise, _bare_path(tmp_path))

    assert log.read_text(encoding="utf-8") == "pyenv\n"
    assert result.returncode != 0


@pytest.mark.unit
@pytest.mark.parametrize("hook_id", HOOKS)
def test_the_mise_the_toolchain_script_installs_is_found_without_path(
    hook_id: str, tmp_path: Path, sample: Path
) -> None:
    """A graphical git client commits without ~/.local/bin on PATH, where script/setup/toolchain puts mise."""
    log = tmp_path / "mise.calls"
    stub = _stub_mise(tmp_path, log, succeed=True)
    local_bin = tmp_path / "home" / ".local" / "bin"
    local_bin.mkdir(parents=True)
    (stub / "mise").rename(local_bin / "mise")

    result = _run(_entry(hook_id), sample, _bare_path(tmp_path))

    assert result.returncode == 0, result.stdout + result.stderr
    assert f"pinned {hook_id}" in log.read_text(encoding="utf-8")


@pytest.mark.unit
@pytest.mark.parametrize("hook_id", HOOKS)
def test_the_version_mise_pins_comes_before_path(hook_id: str, tmp_path: Path, sample: Path) -> None:
    """Another release from a package manager would format and complain differently than script/shell-check."""
    log = tmp_path / "mise.calls"
    other = _tool(tmp_path / "elsewhere", hook_id, tmp_path / "ran", "path")

    result = _run(_entry(hook_id), sample, other, _stub_mise(tmp_path, log, succeed=True), _bare_path(tmp_path))

    assert result.returncode == 0, result.stdout + result.stderr
    assert log.read_text(encoding="utf-8").splitlines() == [f"which {hook_id}", f"pinned {hook_id}"]
    assert not (tmp_path / "ran").exists()


@pytest.mark.unit
@pytest.mark.parametrize("hook_id", HOOKS)
def test_a_mise_that_cannot_resolve_the_tool_falls_back_to_path(hook_id: str, tmp_path: Path, sample: Path) -> None:
    """A mise older than mise.toml's min_version refuses to run at all; the scripts use PATH then, so the hooks do."""
    log = tmp_path / "mise.calls"
    other = _tool(tmp_path / "elsewhere", hook_id, tmp_path / "ran", "path")

    result = _run(_entry(hook_id), sample, other, _stub_mise(tmp_path, log, succeed=False), _bare_path(tmp_path))

    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "ran").read_text(encoding="utf-8") == "path\n"
