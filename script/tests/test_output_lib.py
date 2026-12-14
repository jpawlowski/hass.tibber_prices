"""Tests for script/.lib/output.sh, the library every script sources."""

import json
import os
from pathlib import Path
import pty
import shutil
import signal
import subprocess
import time

import pytest

LIBRARY = Path(__file__).parents[1] / ".lib" / "output.sh"


def _bash(cwd: Path, path: str, script: str, *, tty: int | None = None, **env: str) -> subprocess.CompletedProcess[str]:
    base = {key: value for key, value in os.environ.items() if key != "VIRTUAL_ENV"}
    base.update({"HOME": str(cwd), "PATH": path, **env})
    return subprocess.run(
        ["bash", "-c", f'source "{LIBRARY}"; {script}'],
        cwd=cwd,
        stdout=subprocess.PIPE if tty is None else tty,
        stderr=subprocess.PIPE,
        text=True,
        env=base,
        check=False,
        timeout=60,
    )


@pytest.mark.unit
def test_scripts_get_what_mise_resolves(tmp_path: Path, system_path: str) -> None:
    """With mise and a mise.toml, a script runs with mise's PATH and venv, whatever its caller activated."""
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "mise").write_text(
        "#!/usr/bin/env bash\necho 'export PATH=\"/venv/bin:$PATH\"; export VIRTUAL_ENV=/venv'\n", encoding="utf-8"
    )
    (fake / "mise").chmod(0o755)
    (tmp_path / "mise.toml").write_text("[tools]\n", encoding="utf-8")

    result = _bash(tmp_path, system_path, 'printf "%s %s" "$VIRTUAL_ENV" "${PATH%%:*}"', PATH=f"{fake}:{system_path}")

    assert result.stdout == "/venv /venv/bin"


@pytest.mark.unit
def test_without_mise_nothing_changes(tmp_path: Path, system_path: str) -> None:
    """A machine without mise keeps its own PATH; the scripts fall back to it."""
    result = _bash(tmp_path, system_path, 'printf "%s" "$PATH"')

    assert result.stdout == system_path


@pytest.mark.unit
@pytest.mark.parametrize(("exit_code", "state"), [(0, "done"), (3, "failed")])
def test_track_run_records_the_outcome(tmp_path: Path, system_path: str, exit_code: int, state: str) -> None:
    """A tracked script ends up done or failed, and leaves no PID behind."""
    _bash(tmp_path, system_path, f"track_run setup; exit {exit_code}")

    assert _bash(tmp_path, system_path, "run_state setup").stdout == state
    assert not (tmp_path / ".local" / "setup.pid").exists()


@pytest.mark.unit
def test_dead_process_counts_as_failed(tmp_path: Path, system_path: str) -> None:
    """A run whose process vanished without recording its end is not still running."""
    (tmp_path / ".local").mkdir()
    (tmp_path / ".local" / "setup.status").write_text("running\n", encoding="utf-8")
    with subprocess.Popen(["true"]) as finished:
        finished.wait()
    (tmp_path / ".local" / "setup.pid").write_text(f"{finished.pid}\n", encoding="utf-8")

    assert _bash(tmp_path, system_path, "run_state setup").stdout == "failed"


@pytest.mark.unit
@pytest.mark.skipif(not Path("/proc/stat").exists(), reason="needs the boot time from /proc/stat")
def test_a_run_from_before_this_boot_counts_as_none(tmp_path: Path, system_path: str) -> None:
    """A cloud snapshot can carry the status of a run it interrupted; that run is gone, not failed, so it starts again."""
    (tmp_path / ".local").mkdir()
    status = tmp_path / ".local" / "setup.status"
    status.write_text("running\n", encoding="utf-8")
    (tmp_path / ".local" / "setup.pid").write_text("999999999\n", encoding="utf-8")
    os.utime(status, (1_000_000_000, 1_000_000_000))

    assert _bash(tmp_path, system_path, "run_state setup").stdout == ""


@pytest.mark.unit
def test_exclusive_run_refuses_a_second_one(tmp_path: Path, system_path: str) -> None:
    """While a run is alive, an exclusive second one stops instead of competing for the environment."""
    with subprocess.Popen(["sleep", "10"]) as alive:
        try:
            (tmp_path / ".local").mkdir()
            (tmp_path / ".local" / "setup.status").write_text("running\n", encoding="utf-8")
            (tmp_path / ".local" / "setup.pid").write_text(f"{alive.pid}\n", encoding="utf-8")
            result = _bash(tmp_path, system_path, "track_run setup --exclusive; echo started")
        finally:
            alive.kill()

    assert result.returncode != 0
    assert "already running" in result.stdout + result.stderr
    assert "started" not in result.stdout


@pytest.mark.unit
def test_wait_for_run_returns_once_the_other_run_ends(tmp_path: Path, system_path: str) -> None:
    """A second run waits for the first instead of working on the same environment beside it."""
    (tmp_path / ".local").mkdir()
    (tmp_path / ".local" / "setup.status").write_text("running\n", encoding="utf-8")
    # Started through a shell that exits at once, so the system reaps it when it ends, as with a real run.
    pid = subprocess.run(
        ["bash", "-c", "sleep 1 >/dev/null 2>&1 & echo $!"], capture_output=True, text=True, check=True
    ).stdout
    (tmp_path / ".local" / "setup.pid").write_text(pid, encoding="utf-8")
    result = _bash(tmp_path, system_path, "wait_for_run setup 10 && run_state setup")

    assert result.returncode == 0
    assert result.stdout.endswith("failed")


@pytest.mark.unit
def test_wait_for_run_gives_up_at_its_limit(tmp_path: Path, system_path: str) -> None:
    """A run that never ends does not hold the next one forever."""
    with subprocess.Popen(["sleep", "10"]) as other:
        try:
            (tmp_path / ".local").mkdir()
            (tmp_path / ".local" / "setup.status").write_text("running\n", encoding="utf-8")
            (tmp_path / ".local" / "setup.pid").write_text(f"{other.pid}\n", encoding="utf-8")
            result = _bash(tmp_path, system_path, "wait_for_run setup 1")
        finally:
            other.kill()

    assert result.returncode == 1


@pytest.mark.unit
@pytest.mark.skipif(shutil.which("flock") is None, reason="needs flock")
def test_the_run_lock_decides_where_the_pid_cannot(tmp_path: Path, system_path: str) -> None:
    """A cloud hook may not see bootstrap's PID; the lock track_run holds is visible from any namespace."""
    holder = subprocess.Popen(
        ["bash", "-c", f'source "{LIBRARY}"; track_run setup; sleep 30'],
        cwd=tmp_path,
        env={**os.environ, "HOME": str(tmp_path)},
        start_new_session=True,
    )
    try:
        lock = tmp_path / ".local" / "setup.lock"
        deadline = time.monotonic() + 10
        while not (lock.exists() and _bash(tmp_path, system_path, "run_state setup").stdout == "running"):
            assert time.monotonic() < deadline, "the run never reported running"
            time.sleep(0.05)
        (tmp_path / ".local" / "setup.pid").write_text("999999999\n", encoding="utf-8")

        assert _bash(tmp_path, system_path, "run_state setup").stdout == "running"
    finally:
        # The lock is inherited, so the run counts as alive until every process it started is gone.
        os.killpg(holder.pid, signal.SIGKILL)
        holder.wait()

    assert _bash(tmp_path, system_path, "run_state setup").stdout == "failed"


def _dev_config(tmp_path: Path) -> Path:
    storage = tmp_path / ".storage"
    storage.mkdir()
    (storage / "dev_password").write_text("not-a-real-password\n", encoding="utf-8")
    users = {"data": {"users": [{"username": "dev"}]}}
    (storage / "auth_provider.homeassistant").write_text(json.dumps(users), encoding="utf-8")
    return tmp_path


def _login_on_terminal(cwd: Path, path: str, *, ai_agent: str = "", claudecode: str = "") -> str:
    master, slave = pty.openpty()
    try:
        script = f'show_dev_login "{_dev_config(cwd)}"'
        result = _bash(cwd, path, script, tty=slave, AI_AGENT=ai_agent, CLAUDECODE=claudecode)
        assert result.returncode == 0, result.stderr
        os.set_blocking(master, False)
        try:
            return os.read(master, 4096).decode()
        except BlockingIOError:
            return ""
    finally:
        os.close(slave)
        os.close(master)


@pytest.mark.unit
def test_a_developer_terminal_shows_the_login(tmp_path: Path, system_path: str) -> None:
    """Nobody has to open the password file to sign in to the UI."""
    assert "dev / not-a-real-password" in _login_on_terminal(tmp_path, system_path)


@pytest.mark.unit
@pytest.mark.parametrize("marker", ["claudecode", "ai_agent"])
def test_an_agent_is_not_shown_the_password(tmp_path: Path, system_path: str, marker: str) -> None:
    """Agents are denied the password file, so the start output must not hand it to them."""
    agent = {"claudecode": "", "ai_agent": "", marker: "1"}

    assert _login_on_terminal(tmp_path, system_path, **agent) == ""


@pytest.mark.unit
def test_captured_output_holds_no_password(tmp_path: Path, system_path: str) -> None:
    """A pipe, a preview server's log or CI keeps what it receives."""
    script = f'show_dev_login "{_dev_config(tmp_path)}"'
    result = _bash(tmp_path, system_path, script, AI_AGENT="", CLAUDECODE="")

    assert (result.returncode, result.stdout) == (0, "")


@pytest.mark.unit
@pytest.mark.parametrize("system", ["MINGW64_NT-10.0-26100", "MSYS_NT-10.0-26100", "CYGWIN_NT-10.0-26100"])
def test_native_windows_stops_every_script(tmp_path: Path, system_path: str, system: str) -> None:
    """Every script sources the library, so the refusal is the same wherever someone starts."""
    (tmp_path / "uname").write_text(f"#!/usr/bin/env bash\necho {system}\n", encoding="utf-8")
    (tmp_path / "uname").chmod(0o755)

    result = _bash(tmp_path, system_path, "echo ran", PATH=f"{tmp_path}:{system_path}")

    assert result.returncode == 1
    assert result.stdout == ""
    assert "natively on Windows" in result.stderr
