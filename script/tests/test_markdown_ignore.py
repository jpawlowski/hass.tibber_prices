"""Tests for script/.lib/markdown_ignore.sh, the project's own Markdown ignores."""

from pathlib import Path
import shutil
import subprocess

import pytest

REPO_ROOT = Path(__file__).parents[2]
LIB = REPO_ROOT / "script" / ".lib" / "markdown_ignore.sh"
NPM_BIN = REPO_ROOT / "node_modules" / ".bin"


def _lint_globs(tmp_path: Path, patterns: str | None) -> list[str]:
    """Source the library in tmp_path and return the markdownlint exclusion globs it built."""
    if patterns is not None:
        (tmp_path / ".markdownignore").write_text(patterns, encoding="utf-8")
    result = subprocess.run(
        ["bash", "-c", f'source "{LIB}"; printf "%s\\n" "${{MARKDOWN_LINT_IGNORE[@]}}"'],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    return [line for line in result.stdout.splitlines() if line]


@pytest.mark.unit
def test_without_the_file_markdownlint_excludes_nothing(tmp_path: Path) -> None:
    """A repository that never created the file lints everything as before."""
    assert _lint_globs(tmp_path, None) == []


@pytest.mark.unit
def test_patterns_become_markdownlint_exclusions(tmp_path: Path) -> None:
    """Directories, anchored paths and bare names follow gitignore; comments and negations are skipped."""
    patterns = "# MDX site\ndocs/user/\nNOTES.md\nlegacy/\n/TODO.md \t\r\n!docs/user/keep.md\n\n"

    assert _lint_globs(tmp_path, patterns) == ["#docs/user/**", "#**/NOTES.md", "#**/legacy/**", "#TODO.md"]


@pytest.mark.unit
@pytest.mark.skipif(not (NPM_BIN / "prettier").exists(), reason="Node.js dependencies not installed")
def test_both_tools_skip_an_ignored_file_even_when_named(tmp_path: Path) -> None:
    """The pre-commit hooks pass file names; an ignored one is skipped, the others are still checked."""
    for name in (".gitignore", ".prettierignore", ".markdownlint-cli2.jsonc", ".markdownlint.json", ".prettierrc.yml"):
        if (REPO_ROOT / name).exists():
            shutil.copy(REPO_ROOT / name, tmp_path / name)
    (tmp_path / ".markdownignore").write_text("docs/user/\n", encoding="utf-8")
    (tmp_path / "docs" / "user").mkdir(parents=True)
    (tmp_path / "docs" / "user" / "page.md").write_text("#  Bad\n* item\n<font>x</font>\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Fine\n", encoding="utf-8")
    script = (
        f'source "{LIB}"; '
        f'"{NPM_BIN}/prettier" "${{MARKDOWN_PRETTIER_IGNORE[@]}}" --check "$@" && '
        f'"{NPM_BIN}/markdownlint-cli2" "$@" "${{MARKDOWN_LINT_IGNORE[@]}}"'
    )

    result = subprocess.run(
        ["bash", "-c", script, "--", "docs/user/page.md", "README.md"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
