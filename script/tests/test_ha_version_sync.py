"""Tests for script/ha-version-sync, against a stand-in for PyPI."""

from collections.abc import Generator
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

SCRIPT_DIR = Path(__file__).parents[1]
FLOOR_MATCH = re.search(
    r'^BLUEPRINT_FLOOR = "((\d{4})\.\d+)"$', (SCRIPT_DIR / "ha-version-sync").read_text(), re.MULTILINE
)
assert FLOOR_MATCH is not None
FLOOR = FLOOR_MATCH[1]
_year, _month = (int(part) for part in FLOOR.split("."))
BELOW_FLOOR = f"{_year}.{_month - 1}.0" if _month > 1 else f"{_year - 1}.12.0"
FLOOR_PIN = f"pytest-homeassistant=={FLOOR}.9"
RELEASES = {
    ("homeassistant", f"{FLOOR}.9"): {"requires_python": ">=3.14.2"},
    ("homeassistant", "2026.11.9"): {"requires_python": ">=3.14.2"},
    ("homeassistant", "2026.10.4"): {"requires_python": ">=3.14.2"},
    ("pytest-homeassistant-custom-component", "0.13.375"): {"requires_dist": ["homeassistant==2026.10.4"]},
}


@pytest.fixture
def pypi(tmp_path: Path) -> Generator[str]:
    """Serve RELEASES the way PyPI's JSON API does, from a separate process the socket guard does not cover."""
    root = tmp_path / "pypi"
    for (package, version), info in RELEASES.items():
        (root / package / version).mkdir(parents=True)
        (root / package / version / "json").write_text(json.dumps({"info": info}), encoding="utf-8")
    server = subprocess.Popen(
        [sys.executable, "-u", "-m", "http.server", "0", "--bind", "127.0.0.1", "--directory", str(root)],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    assert server.stdout is not None
    port = re.search(r"port (\d+)", server.stdout.readline())
    assert port is not None
    yield f"http://127.0.0.1:{port.group(1)}"
    server.terminate()
    server.wait()
    server.stdout.close()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository holding the script and the files it reads, without an HA_VERSION override or workflows."""
    root = tmp_path / "repo"
    (root / "script" / ".lib").mkdir(parents=True)
    shutil.copy(SCRIPT_DIR / "ha-version-sync", root / "script" / "ha-version-sync")
    shutil.copy(SCRIPT_DIR / ".lib" / "output.sh", root / "script" / ".lib" / "output.sh")
    (root / "pyproject.toml").write_text('requires-python = ">=3.14"\n', encoding="utf-8")
    (root / "mise.toml").write_text('[tools]\npython = "3.14.9"\n', encoding="utf-8")
    return root


def _run(
    repo: Path, pypi: str, pin: str, minimum: str, accepted: str | None = FLOOR
) -> subprocess.CompletedProcess[str]:
    """Run the script with this test pin and hacs.json minimum, below the blueprint's floor accepted by default."""
    project = repo / ".config" / "mise" / "conf.d" / "project.toml"
    project.parent.mkdir(parents=True, exist_ok=True)
    project.write_text(
        "" if accepted is None else f'[env]\nHA_BLUEPRINT_FLOOR_ACCEPTED = "{accepted}"\n', encoding="utf-8"
    )
    (repo / "requirements_test.txt").write_text(f"{pin}\n", encoding="utf-8")
    (repo / "hacs.json").write_text(json.dumps({"homeassistant": minimum}), encoding="utf-8")
    return subprocess.run(
        [str(repo / "script" / "ha-version-sync")],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "HA_VERSION_SYNC_PYPI_URL": pypi},
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    ("pin", "minimum", "reported"),
    [
        pytest.param("pytest-homeassistant==2026.11.9", "2026.11.0", "2026.11.9 (train 2026.11)", id="new-package"),
        pytest.param(
            "pytest-homeassistant==2026.11.9.post1", "2026.11.0", "2026.11.9 (train 2026.11)", id="repackaged"
        ),
        pytest.param(
            "pytest-homeassistant-custom-component==0.13.375",
            "2026.10.0",
            "2026.10.4 (train 2026.10)",
            id="old-package",
        ),
    ],
)
def test_matching_trains_pass(repo: Path, pypi: str, pin: str, minimum: str, reported: str) -> None:
    """Either package passes when its Home Assistant release is on the hacs.json train, Python check included."""
    result = _run(repo, pypi, pin, minimum)

    assert result.returncode == 0, result.stderr
    assert f"{pin}: {reported}" in result.stdout
    assert ">=3.14.2" in result.stdout
    assert "WARNING" not in result.stderr


@pytest.mark.unit
@pytest.mark.parametrize("pin", ["pytest-homeassistant==2026.11.9", "pytest-homeassistant-custom-component==0.13.375"])
def test_a_pin_older_than_the_minimum_fails(repo: Path, pypi: str, pin: str) -> None:
    """Fixtures older than the minimum in hacs.json fail, whichever package they come from."""
    result = _run(repo, pypi, pin, "2026.12.0")

    assert result.returncode == 1
    assert "older than the minimum in hacs.json" in result.stderr


@pytest.mark.unit
@pytest.mark.parametrize("minimum", ["2026.10.0", "2025.12.0"])
def test_a_pin_newer_than_the_minimum_passes(repo: Path, pypi: str, minimum: str) -> None:
    """A project keeps its own minimum when template sync raises the test pin, across a year boundary too."""
    result = _run(repo, pypi, "pytest-homeassistant==2026.11.9", minimum)

    assert result.returncode == 0, result.stderr
    assert f"hacs.json homeassistant: {minimum}" in result.stdout


@pytest.mark.unit
@pytest.mark.parametrize(("env_version", "ok"), [("2026.10", True), ("latest", True), ("2026.11.9", False)])
def test_ha_version_in_the_env_file_follows_the_minimum(repo: Path, pypi: str, env_version: str, *, ok: bool) -> None:
    """A numeric HA_VERSION has to be on the train of hacs.json, which the minimum environment installs."""
    (repo / ".devcontainer").mkdir()
    (repo / ".devcontainer" / ".env").write_text(f"HA_VERSION={env_version}\n", encoding="utf-8")
    result = _run(repo, pypi, "pytest-homeassistant==2026.11.9", "2026.10.0")

    assert (result.returncode == 0) is ok, result.stderr
    if not ok:
        assert "not on the 2026.10 train of hacs.json" in result.stderr


@pytest.mark.unit
@pytest.mark.parametrize("accepted", [None, "", "2020.1"])
def test_a_minimum_below_the_blueprint_floor_fails(repo: Path, pypi: str, accepted: str | None) -> None:
    """Below the floor fails unless the project accepted exactly this floor, so a raised floor asks again."""
    result = _run(repo, pypi, FLOOR_PIN, BELOW_FLOOR, accepted)

    assert result.returncode == 1
    assert f"older than {FLOOR}" in result.stderr
    assert f'HA_BLUEPRINT_FLOOR_ACCEPTED = "{FLOOR}"' in result.stderr


@pytest.mark.unit
def test_the_accepted_floor_lets_a_lower_minimum_pass(repo: Path, pypi: str) -> None:
    """A project that accepted the current floor keeps its older minimum."""
    result = _run(repo, pypi, FLOOR_PIN, BELOW_FLOOR, FLOOR)

    assert result.returncode == 0, result.stderr


@pytest.mark.unit
@pytest.mark.parametrize(
    ("project", "ok"),
    [
        (f"[env]\nHA_BLUEPRINT_FLOOR_ACCEPTED = '{FLOOR}'\n", True),
        (f'[tools]\nHA_BLUEPRINT_FLOOR_ACCEPTED = "{FLOOR}"\n', False),
        ('env = "x"\n', False),
    ],
)
def test_the_acceptance_is_read_as_toml(repo: Path, pypi: str, project: str, *, ok: bool) -> None:
    """Any TOML spelling under [env] counts, the key elsewhere does not, and a malformed env table fails cleanly."""
    _run(repo, pypi, FLOOR_PIN, BELOW_FLOOR, None)
    (repo / ".config" / "mise" / "conf.d" / "project.toml").write_text(project, encoding="utf-8")
    result = subprocess.run(
        [str(repo / "script" / "ha-version-sync")],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "HA_VERSION_SYNC_PYPI_URL": pypi},
    )

    assert (result.returncode == 0) is ok, result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.unit
def test_a_minimum_on_the_floor_needs_no_acceptance(repo: Path, pypi: str) -> None:
    """The floor itself is supported."""
    result = _run(repo, pypi, FLOOR_PIN, f"{FLOOR}.0", None)

    assert result.returncode == 0, result.stderr


@pytest.mark.unit
def test_a_missing_pin_fails(repo: Path, pypi: str) -> None:
    """Without either package in requirements_test.txt there is nothing to compare."""
    result = _run(repo, pypi, "pytest==9.0.3", "2026.11.0")

    assert result.returncode == 1
    assert "pin not found" in result.stderr
