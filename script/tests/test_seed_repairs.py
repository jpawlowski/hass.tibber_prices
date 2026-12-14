"""Tests for script/setup/seed-repairs against Home Assistant's real issue registry, in a throwaway checkout."""

import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

SCRIPT_DIR = Path(__file__).parents[1]
STORE = Path("config/.storage/repairs.issue_registry")


def _checkout(root: Path) -> Path:
    shutil.copytree(SCRIPT_DIR / ".lib", root / "script" / ".lib")
    (root / "script" / "setup").mkdir()
    shutil.copy2(SCRIPT_DIR / "setup" / "seed-repairs", root / "script" / "setup")
    (root / "config").mkdir()
    return root


def _seed(root: Path) -> None:
    """Run seed-repairs with this interpreter standing in for the activated virtual environment."""
    # CI, a dev container and HOME would otherwise decide which environment's config directory is written.
    hidden = {"REMOTE_CONTAINERS", "CODESPACES", "GITHUB_ACTIONS", "HA_ENV_ROOT"}
    env = {
        **{key: value for key, value in os.environ.items() if key not in hidden},
        "HOME": str(root),
        "VIRTUAL_ENV": str(root / "venv"),
        "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}",
    }
    subprocess.run([root / "script" / "setup" / "seed-repairs"], env=env, check=True, timeout=120)


def _issues(root: Path) -> dict[str, str | None]:
    issues = json.loads((root / STORE).read_text(encoding="utf-8"))["data"]["issues"]
    return {issue["issue_id"]: issue["dismissed_version"] for issue in issues}


@pytest.mark.unit
def test_the_core_installation_repair_is_ignored_and_other_issues_stay(tmp_path: Path) -> None:
    """The first start stores the ignored record beside what is there, and later starts leave the store alone."""
    root = _checkout(tmp_path)
    _seed(root)
    store = json.loads((root / STORE).read_text(encoding="utf-8"))
    other = {**store["data"]["issues"][0], "issue_id": "other", "dismissed_version": None}
    # An issue of a config entry makes the registry wait for the config entries while it loads.
    linked = {**other, "issue_id": "linked", "config_entry_id": "removed"}
    store["data"]["issues"] = [other, linked]
    (root / STORE).write_text(json.dumps(store), encoding="utf-8")

    _seed(root)

    issues = _issues(root)
    assert issues["other"] is None
    assert issues["deprecated_method"]

    written = (root / STORE).stat().st_mtime_ns
    _seed(root)
    assert (root / STORE).stat().st_mtime_ns == written


@pytest.mark.unit
def test_a_running_instance_is_left_alone(tmp_path: Path) -> None:
    """Home Assistant would overwrite the record from memory, so nothing is written while it holds its lock."""
    root = _checkout(tmp_path)
    with (root / "config" / ".ha_run.lock").open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _seed(root)

    assert not (root / STORE).exists()


@pytest.mark.unit
def test_an_issue_raised_by_the_config_entries_does_not_replace_the_store(tmp_path: Path) -> None:
    """Two entries with one unique id raise an issue while loading, which must not overwrite what is stored."""
    root = _checkout(tmp_path)
    _seed(root)
    store = json.loads((root / STORE).read_text(encoding="utf-8"))
    store["data"]["issues"] = [{**store["data"]["issues"][0], "issue_id": "other", "dismissed_version": None}]
    (root / STORE).write_text(json.dumps(store), encoding="utf-8")
    entry = {
        "created_at": "2026-01-01T00:00:00+00:00",
        "data": {},
        "disabled_by": None,
        "discovery_keys": {},
        "domain": "demo",
        "minor_version": 1,
        "modified_at": "2026-01-01T00:00:00+00:00",
        "options": {},
        "pref_disable_new_entities": False,
        "pref_disable_polling": False,
        "source": "user",
        "subentries": [],
        "title": "Demo",
        "unique_id": "same",
        "version": 1,
    }
    entries = [{**entry, "entry_id": entry_id} for entry_id in ("first", "second")]
    (root / "config" / ".storage" / "core.config_entries").write_text(
        json.dumps({"version": 1, "minor_version": 5, "key": "core.config_entries", "data": {"entries": entries}}),
        encoding="utf-8",
    )

    _seed(root)

    assert {"other", "deprecated_method"} <= _issues(root).keys()
