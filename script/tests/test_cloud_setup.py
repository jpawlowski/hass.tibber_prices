"""Tests for script/setup/claude-code-cloud and script/setup/codex-cloud, the setup scripts of cloud agents."""

from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).parents[2]


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """A checkout with the script, the shared library and stubs for toolchain and bootstrap that log their calls."""
    repo = tmp_path / "repo"
    (repo / "script" / "setup").mkdir(parents=True)
    shutil.copytree(ROOT / "script" / ".lib", repo / "script" / ".lib")
    shutil.copy(ROOT / "script" / "setup" / "claude-code-cloud", repo / "script" / "setup")
    return repo


def _stub(repo: Path, name: str, code: int) -> None:
    script = repo / "script" / "setup" / name
    script.write_text(f'#!/usr/bin/env bash\necho "{name} $*" >>calls\nexit {code}\n', encoding="utf-8")
    script.chmod(0o755)


def _run(repo: Path, tmp_path: Path, path: str, script: str = "claude-code-cloud") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(repo / "script" / "setup" / script)],
        cwd=tmp_path,
        env={"HOME": str(tmp_path), "PATH": path},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.unit
def test_it_installs_the_toolchain_then_bootstraps(repository: Path, tmp_path: Path, system_path: str) -> None:
    """Mise first, so bootstrap and the plugin install run on the pinned Python, from the repository root."""
    _stub(repository, "toolchain", 0)
    _stub(repository, "bootstrap", 0)
    _stub(repository, "agent-plugins", 0)

    result = _run(repository, tmp_path, system_path)

    assert result.returncode == 0
    assert (repository / "calls").read_text(encoding="utf-8").splitlines() == [
        "toolchain --install-mise",
        "bootstrap ",
        "agent-plugins --strict",
    ]
    assert "Cloud environment ready" in result.stdout + result.stderr


@pytest.mark.unit
@pytest.mark.parametrize("failing", ["toolchain", "bootstrap", "agent-plugins"])
def test_a_failure_never_fails_the_setup_and_leaves_no_status(
    repository: Path, tmp_path: Path, system_path: str, failing: str
) -> None:
    """A failed setup script blocks the session; with no status left, the session-start hook sets everything up."""
    for name in ("toolchain", "bootstrap", "agent-plugins"):
        _stub(repository, name, 3 if name == failing else 0)
    (repository / ".local").mkdir()
    (repository / ".local" / "bootstrap.status").write_text("done\n", encoding="utf-8")

    result = _run(repository, tmp_path, system_path)

    assert result.returncode == 0
    assert "setup failed" in result.stdout + result.stderr
    assert not (repository / ".local" / "bootstrap.status").exists()


@pytest.mark.unit
def test_codex_cloud_runs_the_same_steps_and_stops_at_a_failure(
    repository: Path, tmp_path: Path, system_path: str
) -> None:
    """Codex keeps its own script; it installs the toolchain, then bootstraps, and fails the setup when a step fails."""
    shutil.copy(ROOT / "script" / "setup" / "codex-cloud", repository / "script" / "setup")
    _stub(repository, "toolchain", 3)
    _stub(repository, "bootstrap", 0)

    result = _run(repository, tmp_path, system_path, "codex-cloud")

    assert result.returncode == 3
    assert (repository / "calls").read_text(encoding="utf-8").splitlines() == ["toolchain --install-mise"]
