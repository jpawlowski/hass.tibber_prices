"""Tests for .agents/hooks/session-start.sh, the SessionStart hook every agent runs."""

from collections.abc import Callable
import json
import os
from pathlib import Path
import pty
import re
import shutil
import subprocess
import time

import pytest

ROOT = Path(__file__).parents[2]
HOOK = ROOT / ".agents" / "hooks" / "session-start.sh"
CURRENT_BASH_CANDIDATES = ("/opt/homebrew/bin/bash", "/usr/local/bin/bash")
SETUP_STUB = "#!/usr/bin/env bash\nset -euo pipefail\nsource script/.lib/output.sh\ntrack_run {name}\n{body}\n"


def _stub(repo: Path, name: str, body: str, *, tracked: bool = True) -> None:
    """Replace script/setup/<name> with a stub; a tracked one records its run the way the real script does."""
    script = repo / "script" / "setup" / name
    script.write_text(
        SETUP_STUB.format(name=name, body=body) if tracked else f"#!/usr/bin/env bash\n{body}\n", encoding="utf-8"
    )
    script.chmod(0o755)


def _wait_for(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 10
    while not condition():
        if time.monotonic() >= deadline:
            pytest.fail("condition not met within 10 seconds")
        time.sleep(0.05)


def _reads(path: Path, content: str) -> Callable[[], bool]:
    """True once the file holds exactly this content; a file just created by a shell redirect is still empty."""
    return lambda: path.is_file() and path.read_text(encoding="utf-8").strip() == content


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """A repository with the shared script library and setup stubs; bootstrap creates the venv."""
    repo = tmp_path / "repository"
    (repo / "script" / ".lib").mkdir(parents=True)
    (repo / "script" / "setup").mkdir()
    shutil.copy(ROOT / "script" / ".lib" / "output.sh", repo / "script" / ".lib" / "output.sh")
    shutil.copy(ROOT / "script" / ".lib" / "symlinks.sh", repo / "script" / ".lib" / "symlinks.sh")
    _stub(repo, "bootstrap", "mkdir -p .local/ha-venv/bin && touch .local/ha-venv/bin/activate")
    _stub(repo, "toolchain", "true")
    subprocess.run(["git", "init", "--quiet"], cwd=repo, check=True)
    return repo


def _environment(home: Path, path: str, **env: str) -> dict[str, str]:
    """A clean environment: the caller's, a CI runner's or a dev container's markers would change what the hook sees."""
    return {
        "HOME": str(home),
        "PATH": path,
        "MISE_DATA_DIR": str(home / "mise"),
        "LANG": "C.UTF-8",
        "GIT_CONFIG_NOSYSTEM": "1",
        **env,
    }


def _run(
    cwd: Path | None, home: Path, path: str, *, shell: str = "bash", **env: str
) -> subprocess.CompletedProcess[str]:
    """Run the hook with a SessionStart payload and an environment free of the dev container's markers."""
    payload = json.dumps({"hook_event_name": "SessionStart", **({"cwd": str(cwd)} if cwd else {})})
    return subprocess.run(
        [shell, str(HOOK)],
        input=payload,
        capture_output=True,
        text=True,
        env=_environment(home, path, **env),
        check=False,
        timeout=30,
    )


def _bash_is_old(binary: str) -> bool:
    """True when this binary runs and reports a version older than 4.4, the one the scripts need."""
    check = "((BASH_VERSINFO[0] < 4 || (BASH_VERSINFO[0] == 4 && BASH_VERSINFO[1] < 4)))"
    try:
        return subprocess.run([binary, "-c", check], check=False, timeout=10).returncode == 0
    except OSError:
        return False


OLD_BASH = "/bin/bash"
CURRENT_BASH = shutil.which("bash")
needs_old_bash = pytest.mark.skipif(not _bash_is_old(OLD_BASH), reason=f"{OLD_BASH} is 4.4 or newer, as on Linux")
needs_current_bash = pytest.mark.skipif(
    CURRENT_BASH is None or _bash_is_old(CURRENT_BASH), reason="no bash 4.4 or newer on PATH to hand over to"
)


def _run_searching(
    repository: Path, home: Path, path: str, *candidates: str, **env: str
) -> subprocess.CompletedProcess[str]:
    """Run a copy of the hook under the old bash, searching only these paths for a current one."""
    source = HOOK.read_text(encoding="utf-8")
    shipped = f"bash_candidates=({' '.join(CURRENT_BASH_CANDIDATES)})"
    assert shipped in source, "the hook no longer searches the candidate list these tests replace"
    hook = home / "session-start.sh"
    hook.write_text(source.replace(shipped, f"bash_candidates=({' '.join(candidates)})"), encoding="utf-8")
    return subprocess.run(
        [OLD_BASH, str(hook)],
        input=json.dumps({"hook_event_name": "SessionStart", "cwd": str(repository)}),
        capture_output=True,
        text=True,
        env=_environment(home, path, **env),
        check=False,
        timeout=30,
    )


def _with_stub(home: Path, path: str, name: str, body: str = "") -> str:
    """PATH with a stub command of this name in front."""
    folder = home / f"{name}-bin"
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(f"#!/usr/bin/env bash\n{body}\n", encoding="utf-8")
    (folder / name).chmod(0o755)
    return f"{folder}:{path}"


def _with_uv(home: Path, path: str) -> str:
    """PATH with a uv stub, the least bootstrap needs on a developer's machine."""
    return _with_stub(home, path, "uv")


def _make_venv(repo: Path) -> None:
    (repo / ".local" / "ha-venv" / "bin").mkdir(parents=True)
    (repo / ".local" / "ha-venv" / "bin" / "activate").touch()


def _status(repo: Path, name: str, state: str, pid: int | None = None) -> None:
    (repo / ".local").mkdir(exist_ok=True)
    (repo / ".local" / f"{name}.status").write_text(f"{state}\n", encoding="utf-8")
    if pid is not None:
        (repo / ".local" / f"{name}.pid").write_text(f"{pid}\n", encoding="utf-8")


@pytest.mark.unit
def test_missing_cwd_does_not_block(tmp_path: Path, system_path: str) -> None:
    """Without a cwd the hook says so on stderr and lets the session start."""
    result = _run(None, tmp_path, system_path)
    assert result.returncode == 0
    assert result.stdout == ""
    assert "no usable cwd" in result.stderr


@pytest.mark.unit
def test_local_session_bootstraps_a_checkout_without_venv(repository: Path, tmp_path: Path, system_path: str) -> None:
    """A new worktree on a local machine sets itself up in the background, and the agent is told to say so."""
    _stub(repository, "toolchain", "touch .local/toolchain-ran")
    env_file = tmp_path / "claude-env"
    result = _run(repository, tmp_path, _with_uv(tmp_path, system_path), CLAUDE_ENV_FILE=str(env_file))
    assert result.returncode == 0
    assert "being set up in the background" in result.stdout
    assert "Tell the developer" in result.stdout
    assert "mise env -s bash" in env_file.read_text(encoding="utf-8")
    _wait_for(_reads(repository / ".local" / "bootstrap.status", "done"))
    assert (repository / ".local" / "ha-venv" / "bin" / "activate").exists()
    assert not (repository / ".local" / "toolchain-ran").exists()

    again = _run(repository, tmp_path, system_path)
    assert again.stdout == ""


@pytest.mark.unit
def test_local_session_without_mise_or_uv_does_not_start_a_doomed_bootstrap(
    repository: Path, tmp_path: Path, system_path: str
) -> None:
    """Bootstrap needs mise or uv, and the hook installs mise on a developer's machine only when asked."""
    if shutil.which("mise", path=system_path) or shutil.which("uv", path=system_path):
        pytest.skip("mise or uv is installed system-wide here")
    result = _run(repository, tmp_path, system_path)

    assert "neither mise nor uv is installed" in result.stdout
    assert not (repository / ".local" / "bootstrap.status").exists()


@pytest.mark.unit
def test_local_failed_bootstrap_is_reported_not_retried(repository: Path, tmp_path: Path, system_path: str) -> None:
    """A bootstrap that failed would fail again every session; the agent gets the log instead."""
    _status(repository, "bootstrap", "failed")
    log = repository / ".local" / "bootstrap.log"
    log.write_text("the reason\n", encoding="utf-8")

    result = _run(repository, tmp_path, system_path)

    assert "script/setup/bootstrap failed" in result.stdout
    assert log.read_text(encoding="utf-8") == "the reason\n"


@pytest.mark.unit
def test_local_session_is_silent_when_set_up(repository: Path, tmp_path: Path, system_path: str) -> None:
    """A checkout that is already set up adds nothing to the agent's context."""
    _make_venv(repository)
    result = _run(repository, tmp_path, system_path)
    assert result.returncode == 0
    assert result.stdout == ""


@pytest.mark.unit
def test_toolchain_runs_in_the_background(repository: Path, tmp_path: Path, system_path: str) -> None:
    """The toolchain check never holds up the session; it runs with the session's environment."""
    record = repository / "toolchain-env"
    release = repository / "release"
    _stub(
        repository,
        "toolchain",
        f'for _ in $(seq 200); do [[ -e "{release}" ]] && break; sleep 0.05; done; '
        f'echo "${{REMOTE_CONTAINERS:-}}" >"{record}"',
    )
    _make_venv(repository)

    _run(repository, tmp_path, system_path, REMOTE_CONTAINERS="true")

    assert not record.exists()
    release.touch()
    _wait_for(_reads(repository / ".local" / "toolchain.status", "done"))
    assert record.read_text(encoding="utf-8").strip() == "true"


@pytest.mark.unit
def test_cloud_session_bootstraps_in_background(repository: Path, tmp_path: Path, system_path: str) -> None:
    """A cloud session starts the bootstrap itself, which records how it ended."""
    result = _run(repository, tmp_path, system_path, CLAUDE_CODE_REMOTE="true")
    assert result.returncode == 0
    assert "being set up in the background" in result.stdout
    status = repository / ".local" / "bootstrap.status"
    _wait_for(_reads(status, "done"))
    assert (repository / ".local" / "ha-venv" / "bin" / "activate").exists()

    again = _run(repository, tmp_path, system_path, CLAUDE_CODE_REMOTE="true")
    assert again.stdout == ""


@pytest.mark.unit
def test_cloud_session_reports_a_failed_setup_despite_a_venv(
    repository: Path, tmp_path: Path, system_path: str
) -> None:
    """A bootstrap that created the venv and then failed is not mistaken for a finished one."""
    _make_venv(repository)
    _status(repository, "bootstrap", "failed")

    result = _run(repository, tmp_path, system_path, CLAUDE_CODE_REMOTE="true")

    assert "failed" in result.stdout


@pytest.mark.unit
def test_running_bootstrap_is_not_started_twice(repository: Path, tmp_path: Path, system_path: str) -> None:
    """A bootstrap already running, like the dev container's own setup, is reported instead of requested again."""
    with subprocess.Popen(["sleep", "10"]) as bootstrap:
        try:
            _status(repository, "bootstrap", "running", bootstrap.pid)
            result = _run(repository, tmp_path, system_path)
        finally:
            bootstrap.kill()
    assert "already running" in result.stdout
    assert "being set up in the background" not in result.stdout


@pytest.mark.unit
def test_dead_run_does_not_count_as_running(repository: Path, tmp_path: Path, system_path: str) -> None:
    """A status left at running by a process that is gone is a failed run, not one to wait for."""
    with subprocess.Popen(["true"]) as finished:
        finished.wait()
    _status(repository, "bootstrap", "running", finished.pid)

    result = _run(repository, tmp_path, system_path)

    assert "script/setup/bootstrap failed" in result.stdout
    assert "already running" not in result.stdout


@pytest.mark.unit
def test_run_by_hand_does_not_wait_for_input(repository: Path, tmp_path: Path, system_path: str) -> None:
    """From a terminal the hook works in the current directory instead of waiting for a payload on stdin."""
    _make_venv(repository)
    controller, terminal = pty.openpty()
    try:
        result = subprocess.run(
            ["bash", str(HOOK)],
            stdin=terminal,
            cwd=repository,
            capture_output=True,
            text=True,
            env=_environment(tmp_path, system_path),
            timeout=10,
            check=False,
        )
    finally:
        os.close(terminal)
        os.close(controller)
    assert result.returncode == 0
    assert "ready" in result.stderr


@pytest.mark.unit
def test_run_by_hand_bootstraps_without_addressing_an_agent(repository: Path, tmp_path: Path, system_path: str) -> None:
    """A developer who runs the hook in a checkout without venv gets the setup, not an instruction meant for an agent."""
    controller, terminal = pty.openpty()
    try:
        result = subprocess.run(
            ["bash", str(HOOK)],
            stdin=terminal,
            cwd=repository,
            capture_output=True,
            text=True,
            env=_environment(tmp_path, _with_uv(tmp_path, system_path)),
            timeout=10,
            check=False,
        )
    finally:
        os.close(terminal)
        os.close(controller)
    assert "being set up in the background" in result.stdout
    assert "Tell the developer" not in result.stdout
    _wait_for(_reads(repository / ".local" / "bootstrap.status", "done"))


@pytest.mark.unit
def test_cloud_session_installs_the_plugins_before_it_returns(
    repository: Path, tmp_path: Path, system_path: str
) -> None:
    """Skills of a plugin installed after Claude Code read its skill list reach no session on that machine."""
    _stub(repository, "agent-plugins", "echo plugins >>.local/order; echo '✓ Claude Code: skills@v1'", tracked=False)
    _stub(repository, "bootstrap", "sleep 1; echo bootstrap >>.local/order")

    result = _run(repository, tmp_path, system_path, CLAUDE_CODE_REMOTE="true")

    assert result.returncode == 0
    assert (repository / ".local" / "order").read_text(encoding="utf-8") == "plugins\n"
    _wait_for(_reads(repository / ".local" / "order", "plugins\nbootstrap"))


@pytest.mark.unit
@pytest.mark.parametrize(
    "body",
    ["exit 1", "echo '⚠ Claude Code: 1 step(s) failed'; exit 3"],
    ids=["any-failure", "strict-claude-failure"],
)
def test_a_failed_plugin_install_in_the_cloud_points_at_the_skill_files(
    repository: Path, tmp_path: Path, system_path: str, body: str
) -> None:
    """Without the plugins the agent still finds each skill's procedure on disk; agent-plugins exits 0 on a failure."""
    _stub(repository, "agent-plugins", body, tracked=False)

    result = _run(repository, tmp_path, system_path, CLAUDE_CODE_REMOTE="true")

    assert result.returncode == 0
    assert "Installing the agent plugins failed" in result.stdout
    assert f"{tmp_path}/.claude/plugins/marketplaces/" in result.stdout


def _pinned(repo: Path, local_ref: str) -> None:
    """Project settings pinning v2, and local settings holding the marketplace at local_ref."""
    shutil.copy(ROOT / "script" / ".lib" / "agent_plugins.py", repo / "script" / ".lib" / "agent_plugins.py")
    source = {"source": {"source": "github", "repo": "o/skills", "ref": "v2"}}
    (repo / ".claude").mkdir()
    (repo / ".claude" / "settings.json").write_text(
        json.dumps({"extraKnownMarketplaces": {"skills": source}, "enabledPlugins": {"a@skills": True}}),
        encoding="utf-8",
    )
    local = {"source": {**source["source"], "ref": local_ref}}
    (repo / ".claude" / "settings.local.json").write_text(
        json.dumps({"extraKnownMarketplaces": {"skills": local}}), encoding="utf-8"
    )
    _stub(repo, "agent-plugins", "echo updated >.local/plugins-updated", tracked=False)


@pytest.mark.unit
def test_a_local_pin_left_behind_is_brought_up_to_date(repository: Path, tmp_path: Path, system_path: str) -> None:
    """After a pull that bumped the pin, the next session updates the plugins this checkout installed."""
    _make_venv(repository)
    _pinned(repository, "v1")

    result = _run(repository, tmp_path, system_path)

    assert "at another release than .claude/settings.json pins" in result.stdout
    _wait_for(_reads(repository / ".local" / "plugins-updated", "updated"))


@pytest.mark.unit
def test_a_current_local_pin_starts_nothing(repository: Path, tmp_path: Path, system_path: str) -> None:
    """A checkout on the pinned release adds nothing to the session."""
    _make_venv(repository)
    _pinned(repository, "v2")

    result = _run(repository, tmp_path, system_path)

    assert result.stdout == ""
    time.sleep(0.5)
    assert not (repository / ".local" / "plugins-updated").exists()


@pytest.mark.unit
@pytest.mark.skipif(shutil.which("flock") is None, reason="needs flock")
def test_a_cloud_bootstrap_the_hook_cannot_see_is_not_reported_as_failed(
    repository: Path, tmp_path: Path, system_path: str
) -> None:
    """A second hook run may not see the PID the first one started; the run lock it holds still answers."""
    _status(repository, "bootstrap", "running", 999_999_999)
    lock = repository / ".local" / "bootstrap.lock"
    lock.touch()
    with subprocess.Popen(["flock", str(lock), "sleep", "30"]) as holder:
        try:
            time.sleep(0.3)
            result = _run(repository, tmp_path, system_path, CLAUDE_CODE_REMOTE="true")
        finally:
            holder.kill()

    assert "background run of script/setup/bootstrap failed" not in result.stdout


@pytest.mark.unit
def test_a_stale_cloud_bootstrap_is_still_reported_as_failed(
    repository: Path, tmp_path: Path, system_path: str
) -> None:
    """A run of this boot whose process and lock are gone failed."""
    booted = _boot_time()
    written = time.time() - 15 * 60
    if booted is None or written <= booted:
        pytest.skip("needs a machine that booted more than fifteen minutes ago")
    _status(repository, "bootstrap", "running", 999_999_999)
    os.utime(repository / ".local" / "bootstrap.status", (written, written))

    result = _run(repository, tmp_path, system_path, CLAUDE_CODE_REMOTE="true")

    assert "background run of script/setup/bootstrap failed" in result.stdout


def _boot_time() -> float | None:
    """This machine's boot time from /proc/stat, or None where there is none."""
    try:
        lines = Path("/proc/stat").read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    return next((float(line.split()[1]) for line in lines if line.startswith("btime ")), None)


@pytest.mark.unit
@pytest.mark.skipif(not Path("/proc/stat").exists(), reason="needs the boot time from /proc/stat")
def test_a_cloud_status_from_before_this_boot_starts_the_setup(
    repository: Path, tmp_path: Path, system_path: str
) -> None:
    """A snapshot can carry the status of a bootstrap it interrupted; the session installs and starts it again."""
    _stub(repository, "agent-plugins", "echo '✓ Claude Code: skills@v1'", tracked=False)
    _status(repository, "bootstrap", "running", 999_999_999)
    os.utime(repository / ".local" / "bootstrap.status", (1_000_000_000, 1_000_000_000))

    result = _run(repository, tmp_path, system_path, CLAUDE_CODE_REMOTE="true")

    assert "background run of script/setup/bootstrap failed" not in result.stdout
    assert "being set up in the background" in result.stdout


@pytest.mark.unit
def test_a_cloud_snapshot_with_a_finished_environment_is_brought_up_to_date(
    repository: Path, tmp_path: Path, system_path: str
) -> None:
    """A snapshot may predate the last pull: the plugins are synced first, bootstrap refreshes the rest behind."""
    _make_venv(repository)
    _stub(repository, "agent-plugins", "echo plugins >>.local/order; echo '✓ Claude Code: skills@v1'", tracked=False)
    _stub(repository, "bootstrap", "echo bootstrap >>.local/order")

    result = _run(repository, tmp_path, system_path, CLAUDE_CODE_REMOTE="true")

    assert "brought up to date in the background" in result.stdout
    _wait_for(_reads(repository / ".local" / "order", "plugins\nbootstrap"))


@pytest.mark.unit
@pytest.mark.skipif(not Path("/proc/stat").exists(), reason="needs the boot time from /proc/stat")
def test_a_finished_setup_the_snapshot_carried_is_still_refreshed(
    repository: Path, tmp_path: Path, system_path: str
) -> None:
    """A done from before this boot belongs to the snapshot, not to this machine's own setup."""
    _make_venv(repository)
    _stub(repository, "agent-plugins", "echo '✓ Claude Code: skills@v1'", tracked=False)
    _status(repository, "bootstrap", "done")
    os.utime(repository / ".local" / "bootstrap.status", (1_000_000_000, 1_000_000_000))

    result = _run(repository, tmp_path, system_path, CLAUDE_CODE_REMOTE="true")

    assert "brought up to date in the background" in result.stdout


@pytest.mark.unit
@pytest.mark.skipif(_boot_time() is None, reason="needs the boot time from /proc/stat")
def test_a_failed_setup_the_snapshot_carried_is_retried(repository: Path, tmp_path: Path, system_path: str) -> None:
    """The setup script leaves a failure to the sessions; one from before this boot starts bootstrap again."""
    _make_venv(repository)
    _stub(repository, "agent-plugins", "true", tracked=False)
    _status(repository, "bootstrap", "failed")
    os.utime(repository / ".local" / "bootstrap.status", (1_000_000_000, 1_000_000_000))

    result = _run(repository, tmp_path, system_path, CLAUDE_CODE_REMOTE="true")

    assert "background run of script/setup/bootstrap failed" not in result.stdout
    assert "brought up to date in the background" in result.stdout


@pytest.mark.unit
@pytest.mark.parametrize("system", ["MINGW64_NT-10.0-26100", "MSYS_NT-10.0-26100", "CYGWIN_NT-10.0-26100"])
def test_native_windows_is_reported_and_nothing_is_set_up(
    repository: Path, tmp_path: Path, system_path: str, system: str
) -> None:
    """A bootstrap there cannot succeed, so the session is told to move to WSL2 instead."""
    result = _run(
        repository, tmp_path, _with_stub(tmp_path, _with_uv(tmp_path, system_path), "uname", f"echo {system}")
    )

    assert result.returncode == 0
    assert "natively on Windows" in result.stdout
    assert not (repository / ".local").exists()


@pytest.mark.unit
def test_a_checkout_without_symlinks_names_the_files_and_the_repair(
    repository: Path, tmp_path: Path, system_path: str, record_as_link: Callable[[Path, str], None]
) -> None:
    """Git writes the link target into a plain file there, and git status stays clean."""
    _make_venv(repository)
    (repository / ".claude").mkdir()
    (repository / ".claude" / "skills").write_text("../.agents/skills", encoding="utf-8")
    record_as_link(repository, ".claude/skills")

    result = _run(repository, tmp_path, system_path)

    assert "rm .claude/skills && git --literal-pathspecs checkout -- .claude/skills" in result.stdout


@pytest.mark.unit
def test_the_hook_searches_exactly_the_paths_these_tests_replace() -> None:
    """A candidate added or dropped has to fail here, not quietly change which paths the tests below stand in for."""
    found = re.search(r"^bash_candidates=\((.+)\)$", HOOK.read_text(encoding="utf-8"), re.MULTILINE)

    assert found is not None
    assert tuple(found.group(1).split()) == CURRENT_BASH_CANDIDATES


@pytest.mark.unit
@needs_old_bash
@needs_current_bash
def test_an_old_bash_hands_the_session_over_to_a_current_one(repository: Path, tmp_path: Path) -> None:
    """The payload survives the re-exec, and what the hook starts finds the current bash ahead of the old one."""
    assert CURRENT_BASH is not None
    env_file = tmp_path / "claude-env"

    result = _run_searching(
        repository, tmp_path, _with_uv(tmp_path, "/usr/bin:/bin"), CURRENT_BASH, CLAUDE_ENV_FILE=str(env_file)
    )

    assert result.returncode == 0
    assert "bash 4.4 or newer" not in result.stdout
    assert "being set up in the background" in result.stdout
    link = repository / ".local" / "hook-bash" / "bash"
    assert link.resolve() == Path(CURRENT_BASH).resolve()
    assert str(link.parent) in env_file.read_text(encoding="utf-8")
    _wait_for(_reads(repository / ".local" / "bootstrap.status", "done"))


@pytest.mark.unit
@needs_old_bash
def test_a_candidate_that_cannot_run_is_skipped_like_one_that_is_too_old(repository: Path, tmp_path: Path) -> None:
    """An executable candidate that fails to start is not exec'd: an Intel bash without Rosetta, a broken wrapper."""
    broken = tmp_path / "broken-bash"
    broken.write_text("#!/nonexistent/interpreter\n", encoding="utf-8")
    broken.chmod(0o755)

    result = _run_searching(repository, tmp_path, "/usr/bin:/bin", str(broken))

    assert result.returncode == 0
    assert result.stdout.count("need bash 4.4 or newer") == 1


@pytest.mark.unit
@needs_old_bash
@pytest.mark.parametrize("candidate", ["/nonexistent/bash", OLD_BASH], ids=["missing", "too-old"])
def test_an_old_bash_with_no_current_one_says_so_and_exits_zero(
    repository: Path, tmp_path: Path, candidate: str
) -> None:
    """Nothing loops: a candidate that is missing, or as old as the shell itself, leaves only the message."""
    result = _run_searching(repository, tmp_path, "/usr/bin:/bin", candidate)

    assert result.returncode == 0
    assert result.stdout.count("need bash 4.4 or newer") == 1
    assert candidate in result.stdout


@pytest.mark.unit
@needs_old_bash
@needs_current_bash
def test_the_carried_path_stops_a_second_re_execution(repository: Path, tmp_path: Path) -> None:
    """Already in the environment, it says a re-exec happened, so not even a current candidate is exec'd again."""
    assert CURRENT_BASH is not None

    result = _run_searching(repository, tmp_path, "/usr/bin:/bin", CURRENT_BASH, SESSION_START_BASH=CURRENT_BASH)

    assert result.returncode == 0
    assert result.stdout.count("need bash 4.4 or newer") == 1


@pytest.mark.unit
@needs_current_bash
def test_a_re_executed_session_is_pointed_at_the_bash_that_was_found(
    repository: Path, tmp_path: Path, system_path: str
) -> None:
    """Both the link and its PATH line hang on the carried path, so they hold where no old bash exists to re-exec."""
    assert CURRENT_BASH is not None
    env_file = tmp_path / "claude-env"

    _run(
        repository,
        tmp_path,
        _with_uv(tmp_path, system_path),
        CLAUDE_ENV_FILE=str(env_file),
        SESSION_START_BASH=CURRENT_BASH,
    )

    link = repository / ".local" / "hook-bash" / "bash"
    assert link.resolve() == Path(CURRENT_BASH).resolve()
    assert list(link.parent.glob("bash.*")) == []
    assert str(link.parent) in env_file.read_text(encoding="utf-8")
    _wait_for(_reads(repository / ".local" / "bootstrap.status", "done"))


@pytest.mark.unit
def test_the_session_environment_keeps_mise_inside_this_checkout(
    repository: Path, tmp_path: Path, system_path: str
) -> None:
    """A worktree nested under its main checkout must not pick up that checkout's mise config or its venv."""
    env_file = tmp_path / "claude-env"

    _run(repository, tmp_path, _with_uv(tmp_path, system_path), CLAUDE_ENV_FILE=str(env_file))

    written = env_file.read_text(encoding="utf-8")
    assert written.index("MISE_CEILING_PATHS") < written.index("mise env -s bash")
    sourced = subprocess.run(
        # Sourced twice, as the agent does before every command: the ceiling must not grow an entry each time.
        ["bash", "-c", 'source "$1"; source "$1"; printf "%s" "$MISE_CEILING_PATHS"', "--", str(env_file)],
        capture_output=True,
        text=True,
        env=_environment(tmp_path, system_path),
        check=True,
        timeout=30,
    )
    assert sourced.stdout == str(repository.parent)
    _wait_for(_reads(repository / ".local" / "bootstrap.status", "done"))


def _with_npm(repo: Path, home: Path, path: str) -> str:
    """PATH with an npm, in a checkout whose lock file names packages, and the real installer script."""
    (repo / "package.json").write_text("{}\n", encoding="utf-8")
    (repo / "package-lock.json").write_text("{}\n", encoding="utf-8")
    shutil.copy(ROOT / "script" / "setup" / "node-packages", repo / "script" / "setup" / "node-packages")
    install = 'echo "$*" >>npm.calls; mkdir -p node_modules; touch node_modules/.package-lock.json'
    return _with_stub(home, path, "npm", install)


@pytest.mark.unit
@pytest.mark.parametrize("leftover", [None, "nowhere"], ids=["missing", "dangling"])
def test_a_missing_venv_link_is_restored(
    repository: Path, tmp_path: Path, system_path: str, leftover: str | None
) -> None:
    """The environment itself is intact, but mise, the IDE and the commit hooks look for it at .venv."""
    _make_venv(repository)
    if leftover:
        (repository / ".venv").symlink_to(leftover)

    result = _run(repository, tmp_path, system_path)

    assert result.stdout == ""
    assert (repository / ".venv").readlink() == Path(".local/ha-venv")
    assert (repository / ".venv" / "bin" / "activate").exists()


@pytest.mark.unit
def test_a_restored_venv_link_reaches_what_the_hook_starts(repository: Path, tmp_path: Path, system_path: str) -> None:
    """The first `mise env` ran without the link; the background runs inherit its result unless mise is asked again."""
    _make_venv(repository)
    (repository / "mise.toml").touch()
    _stub(repository, "toolchain", 'echo "${VIRTUAL_ENV:-none}" >.local/toolchain-venv')
    mise = _with_stub(tmp_path, system_path, "mise", '[[ ! -e .venv ]] || echo "export VIRTUAL_ENV=$PWD/.venv"')

    _run(repository, tmp_path, mise)

    _wait_for(_reads(repository / ".local" / "toolchain-venv", str(repository / ".venv")))


@pytest.mark.unit
def test_a_real_venv_directory_is_left_alone(repository: Path, tmp_path: Path, system_path: str) -> None:
    """A .venv somebody made themselves is not the hook's to replace."""
    _make_venv(repository)
    (repository / ".venv").mkdir()
    (repository / ".venv" / "mine").touch()

    result = _run(repository, tmp_path, system_path)

    assert result.stdout == ""
    assert not (repository / ".venv").is_symlink()
    assert [entry.name for entry in (repository / ".venv").iterdir()] == ["mine"]


@pytest.mark.unit
@pytest.mark.parametrize("emptied", [False, True], ids=["missing", "empty-volume"])
def test_missing_npm_packages_are_installed_in_the_background(
    repository: Path, tmp_path: Path, system_path: str, emptied: bool
) -> None:
    """The commit hooks and the push gate need them, and the agent is told what to wait for."""
    _make_venv(repository)
    if emptied:
        (repository / "node_modules").mkdir()
    path = _with_npm(repository, tmp_path, system_path)

    result = _run(repository, tmp_path, path)

    assert ".local/node-packages.status" in result.stdout
    _wait_for(_reads(repository / ".local" / "node-packages.status", "done"))
    assert (repository / "npm.calls").read_text(encoding="utf-8") == "ci --silent\n"

    again = _run(repository, tmp_path, path)
    assert again.stdout == ""


@pytest.mark.unit
def test_a_running_npm_install_is_not_started_twice(repository: Path, tmp_path: Path, system_path: str) -> None:
    """Two `npm ci` in one checkout delete each other's node_modules."""
    _make_venv(repository)
    path = _with_npm(repository, tmp_path, system_path)
    with subprocess.Popen(["sleep", "10"]) as install:
        try:
            _status(repository, "node-packages", "running", install.pid)
            result = _run(repository, tmp_path, path)
        finally:
            install.kill()

    assert "already being installed" in result.stdout
    assert not (repository / "npm.calls").exists()


@pytest.mark.unit
def test_a_failed_npm_install_is_reported_not_retried(repository: Path, tmp_path: Path, system_path: str) -> None:
    """As with bootstrap, the agent gets the log instead of the same failure every session."""
    _make_venv(repository)
    path = _with_npm(repository, tmp_path, system_path)
    _status(repository, "node-packages", "failed")

    result = _run(repository, tmp_path, path)

    assert "script/setup/node-packages failed" in result.stdout
    assert not (repository / "npm.calls").exists()


@pytest.mark.unit
def test_missing_npm_packages_without_npm_are_reported(repository: Path, tmp_path: Path, system_path: str) -> None:
    """The hook installs no Node.js, so it says what is missing."""
    if shutil.which("npm", path=system_path):
        pytest.skip("npm is installed system-wide here")
    _make_venv(repository)
    _with_npm(repository, tmp_path, system_path)

    result = _run(repository, tmp_path, system_path)

    assert "npm is not installed" in result.stdout
    assert not (repository / ".local" / "node-packages.status").exists()


@pytest.mark.unit
def test_a_running_bootstrap_installs_the_npm_packages_itself(
    repository: Path, tmp_path: Path, system_path: str
) -> None:
    """Bootstrap creates the venv before it reaches npm, so a venv without packages is normal meanwhile."""
    _make_venv(repository)
    path = _with_npm(repository, tmp_path, system_path)
    with subprocess.Popen(["sleep", "10"]) as bootstrap:
        try:
            _status(repository, "bootstrap", "running", bootstrap.pid)
            result = _run(repository, tmp_path, path)
        finally:
            bootstrap.kill()

    assert "node-packages" not in result.stdout
    assert not (repository / "npm.calls").exists()


@pytest.mark.unit
def test_a_cloud_session_that_is_set_up_restores_both(repository: Path, tmp_path: Path, system_path: str) -> None:
    """A finished bootstrap of this boot is not run again there, so nothing else would bring them back."""
    _make_venv(repository)
    _status(repository, "bootstrap", "done")
    path = _with_npm(repository, tmp_path, system_path)

    result = _run(repository, tmp_path, path, CLAUDE_CODE_REMOTE="true")

    assert ".local/node-packages.status" in result.stdout
    assert (repository / ".venv" / "bin" / "activate").exists()
    _wait_for(_reads(repository / ".local" / "node-packages.status", "done"))
