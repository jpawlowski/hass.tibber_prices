"""Tests for script/.lib/claude_project_settings.py, the add-only merge of the project's allow rules."""

import importlib.util
import json
from pathlib import Path
import sys

import pytest

MODULE = Path(__file__).parents[1] / ".lib" / "claude_project_settings.py"
SPEC = importlib.util.spec_from_file_location("claude_project_settings", MODULE)
assert SPEC is not None
assert SPEC.loader is not None
settings = importlib.util.module_from_spec(SPEC)
sys.modules["claude_project_settings"] = settings
SPEC.loader.exec_module(settings)


def _write(path: Path, data: object) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.unit
def test_without_a_project_file_nothing_is_written(tmp_path: Path) -> None:
    """Bootstrap in a repository that never created the file leaves the local settings alone."""
    local = tmp_path / "settings.local.json"
    assert settings.merge(tmp_path / "settings.project.json", local) == []
    assert not local.exists()


@pytest.mark.unit
def test_rules_are_added_and_everything_else_is_kept(tmp_path: Path) -> None:
    """The plugins and personal rules already in the local file survive, and no rule is repeated."""
    project = _write(tmp_path / "p.json", {"permissions": {"allow": ["Bash(script/gen:*)", "Bash(script/x)"]}})
    local = _write(
        tmp_path / "l.json",
        {"enabledPlugins": {"a@b": True}, "permissions": {"allow": ["Bash(script/x)"], "deny": ["Read(secret)"]}},
    )

    assert settings.merge(project, local) == ["Bash(script/gen:*)"]
    assert json.loads(local.read_text(encoding="utf-8")) == {
        "enabledPlugins": {"a@b": True},
        "permissions": {"allow": ["Bash(script/x)", "Bash(script/gen:*)"], "deny": ["Read(secret)"]},
    }
    assert settings.merge(project, local) == []


@pytest.mark.unit
def test_a_missing_local_file_is_created(tmp_path: Path) -> None:
    """A fresh clone or cloud session has no local settings yet."""
    project = _write(tmp_path / "p.json", {"permissions": {"allow": ["Bash(script/gen:*)"]}})
    local = tmp_path / ".claude" / "settings.local.json"

    assert settings.merge(project, local) == ["Bash(script/gen:*)"]
    assert json.loads(local.read_text(encoding="utf-8")) == {"permissions": {"allow": ["Bash(script/gen:*)"]}}


@pytest.mark.unit
@pytest.mark.parametrize(
    "data",
    [
        {"permissions": {"allow": [], "deny": ["Edit(x)"]}},
        {"permissions": {"defaultMode": "bypassPermissions"}},
        {"hooks": {}},
        {"permissions": {"allow": "Bash(*)"}},
        {"permissions": {"allow": [""]}},
        ["Bash(*)"],
    ],
    ids=["deny", "mode", "hooks", "not-a-list", "empty-rule", "not-an-object"],
)
def test_anything_but_allow_rules_is_rejected_without_writing(tmp_path: Path, data: object) -> None:
    """The project file can only widen what a script may run, never change modes, hooks or deny rules."""
    project = _write(tmp_path / "p.json", data)
    local = _write(tmp_path / "l.json", {"permissions": {"allow": []}})
    before = local.read_text(encoding="utf-8")

    with pytest.raises(settings.SettingsError):
        settings.merge(project, local)
    assert local.read_text(encoding="utf-8") == before


@pytest.mark.unit
def test_an_unreadable_local_file_is_left_alone(tmp_path: Path) -> None:
    """A local file someone broke by hand is reported, not overwritten."""
    project = _write(tmp_path / "p.json", {"permissions": {"allow": ["Bash(script/gen:*)"]}})
    local = tmp_path / "l.json"
    local.write_text("{not json", encoding="utf-8")

    with pytest.raises(settings.SettingsError):
        settings.merge(project, local)
    assert local.read_text(encoding="utf-8") == "{not json"
