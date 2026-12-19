"""Tests for script/secret-scan: the scan applies the allowances in .betterleaks.toml."""

from pathlib import Path
import shutil
import subprocess

import pytest

REPO_ROOT = Path(__file__).parents[2]
# Joined at runtime, so this file holds no literal the scan of this repository would flag.
EXAMPLE = 'config = {"username": "admin", "pass' + 'word": "Sup3rS3cret' + 'Passw0rd!"}\n'

pytestmark = pytest.mark.skipif(shutil.which("betterleaks") is None, reason="betterleaks is not installed")


def _scan(tmp_path: Path, name: str) -> subprocess.CompletedProcess[str]:
    """Commit one file holding an example password, then scan the history with the copied script."""
    (tmp_path / "script" / ".lib").mkdir(parents=True)
    shutil.copy(REPO_ROOT / "script" / "secret-scan", tmp_path / "script")
    shutil.copy(REPO_ROOT / "script" / ".lib" / "output.sh", tmp_path / "script" / ".lib")
    shutil.copy(REPO_ROOT / ".betterleaks.toml", tmp_path)
    (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / name).write_text(f"```python\n{EXAMPLE}```\n" if name.endswith(".md") else EXAMPLE, encoding="utf-8")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run([*git, "add", "--all"], cwd=tmp_path, check=True)
    subprocess.run([*git, "commit", "-qm", "x", "--no-verify"], cwd=tmp_path, check=True)
    return subprocess.run(
        [str(tmp_path / "script" / "secret-scan"), "--all"], cwd=tmp_path, capture_output=True, text=True, check=False
    )


@pytest.mark.unit
def test_an_example_password_in_documentation_passes(tmp_path: Path) -> None:
    """Skills and docs name example passwords; .betterleaks.toml allows them, so the scan must read it."""
    result = _scan(tmp_path, ".agents/skills/example/SKILL.md")
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.unit
def test_the_same_password_in_code_fails(tmp_path: Path) -> None:
    """The allowance is limited to documentation, tests and translations."""
    result = _scan(tmp_path, "custom_components/example/api.py")
    assert result.returncode != 0


@pytest.mark.unit
def test_staged_scan_reads_the_index_not_the_working_tree(tmp_path: Path) -> None:
    """Betterleaks gets the staged changes as a patch: a staged secret fails, an unstaged one does not."""
    (tmp_path / "script" / ".lib").mkdir(parents=True)
    shutil.copy(REPO_ROOT / "script" / "secret-scan", tmp_path / "script")
    shutil.copy(REPO_ROOT / "script" / ".lib" / "output.sh", tmp_path / "script" / ".lib")
    shutil.copy(REPO_ROOT / ".betterleaks.toml", tmp_path)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    scan = [str(tmp_path / "script" / "secret-scan"), "--staged"]

    (tmp_path / "api.py").write_text(EXAMPLE, encoding="utf-8")
    unstaged = subprocess.run(scan, cwd=tmp_path, capture_output=True, text=True, check=False)
    subprocess.run(["git", "add", "api.py"], cwd=tmp_path, check=True)
    staged = subprocess.run(scan, cwd=tmp_path, capture_output=True, text=True, check=False)

    assert unstaged.returncode == 0, unstaged.stdout + unstaged.stderr
    assert staged.returncode != 0
