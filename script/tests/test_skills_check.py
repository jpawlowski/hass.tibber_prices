"""Regression tests for synchronized skill catalogue validation."""

from pathlib import Path
import subprocess
import sys

import pytest

CHECKER = Path(__file__).parents[1] / ".lib" / "skills_check.py"


def _write_minimal_skill_repository(path: Path, *, blueprint: bool) -> None:
    """Create a repository whose README, but not AGENTS.md, lists one skill."""
    skill_dir = path / ".agents" / "skills" / "example-skill"
    skill_dir.mkdir(parents=True)
    (path / ".agents" / "instructions").mkdir()
    (skill_dir / "SKILL.md").write_text(
        "---\nname: example-skill\ndescription: Validate the test catalogue behavior.\n---\n\n# Example skill\n",
        encoding="utf-8",
    )
    (path / ".agents" / "skills" / "README.md").write_text(
        "[`example-skill`](example-skill/SKILL.md)\n",
        encoding="utf-8",
    )
    (path / "AGENTS.md").write_text(
        "<!-- repo-role:start -->\nRepository role\n<!-- repo-role:end -->\n",
        encoding="utf-8",
    )
    if blueprint:
        (path / "initialize.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")


@pytest.mark.unit
@pytest.mark.parametrize(("blueprint", "expected_returncode"), [(False, 0), (True, 1)])
def test_agents_catalogue_is_required_only_in_blueprint(
    tmp_path: Path,
    *,
    blueprint: bool,
    expected_returncode: int,
) -> None:
    """Template sync may add a skill without replacing downstream AGENTS.md."""
    _write_minimal_skill_repository(tmp_path, blueprint=blueprint)

    result = subprocess.run(
        [sys.executable, str(CHECKER)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == expected_returncode
    if blueprint:
        assert "example-skill is not linked from this catalogue" in result.stdout
    else:
        assert "1 synchronized catalogue(s) are complete" in result.stdout


@pytest.mark.unit
@pytest.mark.parametrize(("routed", "expected_returncode"), [(False, 1), (True, 0)])
def test_project_instructions_file_needs_a_routing_row(
    tmp_path: Path,
    *,
    routed: bool,
    expected_returncode: int,
) -> None:
    """Codex and OpenCode find a project instructions file only through AGENTS.md."""
    _write_minimal_skill_repository(tmp_path, blueprint=False)
    patterns = "custom_components/**/periods/**/*.py"
    (tmp_path / ".agents" / "instructions" / "myint.periods.instructions.md").write_text(
        f'---\nname: "Periods"\ndescription: "Period rules"\napplyTo: "{patterns}"\npaths:\n  - "{patterns}"\n---\n\n'
        "# Periods\n",
        encoding="utf-8",
    )
    if routed:
        with (tmp_path / "AGENTS.md").open("a", encoding="utf-8") as agents:
            agents.write("| periods | — | `myint.periods` |\n")

    result = subprocess.run(
        [sys.executable, str(CHECKER)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == expected_returncode, result.stdout
    assert ("does not name myint.periods" in result.stdout) is not routed


@pytest.mark.unit
@pytest.mark.parametrize(("retired", "expected_returncode"), [(False, 1), (True, 0)])
def test_a_link_to_a_retired_skill_is_not_broken(tmp_path: Path, *, retired: bool, expected_returncode: int) -> None:
    """Template sync restores the catalogue rows of a retired one-time skill; only an unlisted gap is an error."""
    _write_minimal_skill_repository(tmp_path, blueprint=False)
    with (tmp_path / ".agents" / "skills" / "README.md").open("a", encoding="utf-8") as catalogue:
        catalogue.write("[`blueprint-import`](blueprint-import/SKILL.md)\n")
    if retired:
        (tmp_path / ".templatesyncignore").write_text(".agents/skills/blueprint-import/\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(CHECKER)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == expected_returncode, result.stdout
    assert ("links to a missing file: blueprint-import/SKILL.md" in result.stdout) is not retired


@pytest.mark.unit
def test_a_link_into_any_sync_ignored_path_is_not_broken(tmp_path: Path) -> None:
    """A project that removed a synced document and lists it keeps the links to it, like a retired skill."""
    _write_minimal_skill_repository(tmp_path, blueprint=False)
    with (tmp_path / ".agents" / "skills" / "README.md").open("a", encoding="utf-8") as catalogue:
        catalogue.write("[migration](../../docs/blueprint/MIGRATION.md)\n")
    (tmp_path / ".templatesyncignore").write_text("# Removed here\ndocs/blueprint/\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(CHECKER)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout


@pytest.mark.unit
def test_a_link_into_a_sync_ignored_path_the_project_keeps_is_checked(tmp_path: Path) -> None:
    """docs/ is listed because the project owns it, not because it is gone, so a typo there is still broken."""
    _write_minimal_skill_repository(tmp_path, blueprint=False)
    (tmp_path / "docs").mkdir(exist_ok=True)
    with (tmp_path / ".agents" / "skills" / "README.md").open("a", encoding="utf-8") as catalogue:
        catalogue.write("[architecture](../../docs/MISSING_PAGE.md)\n")
    (tmp_path / ".templatesyncignore").write_text("docs/\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(CHECKER)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert "links to a missing file: ../../docs/MISSING_PAGE.md" in result.stdout


@pytest.mark.unit
@pytest.mark.parametrize(
    ("name", "in_agents", "expected_returncode"),
    [
        pytest.param("tibber-periods", True, 0, id="own-skill-in-agents"),
        pytest.param("tibber-periods", False, 1, id="own-skill-nowhere"),
        pytest.param("blueprint-extra", True, 1, id="shipped-skill-needs-readme"),
    ],
)
def test_an_own_skill_may_be_listed_in_agents_md_instead_of_the_synced_readme(
    tmp_path: Path, name: str, *, in_agents: bool, expected_returncode: int
) -> None:
    """Every sync replaces the README, so a project skill routed from AGENTS.md passes in an initialised repository."""
    _write_minimal_skill_repository(tmp_path, blueprint=False)
    skill_dir = tmp_path / ".agents" / "skills" / name
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: Validate the test catalogue behavior.\n---\n\n# A skill\n",
        encoding="utf-8",
    )
    if in_agents:
        with (tmp_path / "AGENTS.md").open("a", encoding="utf-8") as agents:
            agents.write(f"\n| periods | [`{name}`](.agents/skills/{name}/SKILL.md) |\n")

    result = subprocess.run([sys.executable, str(CHECKER)], cwd=tmp_path, capture_output=True, text=True, check=False)

    assert result.returncode == expected_returncode, result.stdout
    assert (f"{name} is not linked from this catalogue" in result.stdout) is (expected_returncode == 1)
