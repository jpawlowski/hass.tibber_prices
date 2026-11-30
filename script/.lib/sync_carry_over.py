"""
Carry a project's own entries from files the template sync replaces into the project-owned files beside them.

Two synced files used to be where a project added its own lines: ``.prettierignore`` and ``.markdownlint-cli2.jsonc``
for Markdown it keeps away from the formatters, ``.claude/settings.json`` for its own allow rules. Each now has a
project-owned counterpart the sync leaves alone — ``.markdownignore`` and ``.claude/settings.project.json`` — and the
sync replaces the old file with the blueprint's. On the sync branch, the base branch still has the project's version,
so this module writes the ignore lines the base branch had and the blueprint's version does not into
``.markdownignore``, once: only while the base branch has no such file. Allow rules it only lists for review.

Invoked by script/prune-blueprint with the base ref; not intended to be run directly. Runs on the system python3 of
a CI runner, so it keeps to syntax older Python versions parse.
"""

import json
from pathlib import Path
import re
import subprocess
import sys

MARKDOWN_IGNORE = Path(".markdownignore")
PRETTIER_IGNORE = Path(".prettierignore")
MARKDOWNLINT_CONFIG = Path(".markdownlint-cli2.jsonc")
CLAUDE_SETTINGS = Path(".claude/settings.json")
PROJECT_SETTINGS = Path(".claude/settings.project.json")

_JSONC_TOKENS = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|,(?=\s*[}\]])', re.DOTALL)


def _at(ref: str, path: Path) -> str | None:
    """The file at ref, or None where ref has none."""
    result = subprocess.run(["git", "show", f"{ref}:{path.as_posix()}"], capture_output=True, text=True, check=False)
    return result.stdout if result.returncode == 0 else None


def _jsonc(text: str) -> dict:
    """Parse JSON with comments and trailing commas, as markdownlint-cli2 reads its configuration."""
    data = json.loads(_JSONC_TOKENS.sub(lambda m: m.group(0) if m.group(0).startswith('"') else "", text))
    return data if isinstance(data, dict) else {}


def _ignore_lines(text: str | None) -> list[str]:
    """The patterns of a gitignore-style file, without comments and blank lines."""
    if text is None:
        return []
    return [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]


def own_markdown_ignores(base: str) -> list[str]:
    """Patterns the base branch's two ignore files had and the blueprint's versions on this branch lack."""
    theirs = set(_ignore_lines(PRETTIER_IGNORE.read_text(encoding="utf-8") if PRETTIER_IGNORE.is_file() else None))
    own = [line for line in _ignore_lines(_at(base, PRETTIER_IGNORE)) if line not in theirs]
    base_lint = _at(base, MARKDOWNLINT_CONFIG)
    if base_lint is not None and MARKDOWNLINT_CONFIG.is_file():
        theirs_lint = set(_jsonc(MARKDOWNLINT_CONFIG.read_text(encoding="utf-8")).get("ignores", []))
        own += [glob for glob in _jsonc(base_lint).get("ignores", []) if glob not in theirs_lint]
    return list(dict.fromkeys(own))


def own_allow_rules(base: str) -> list[str]:
    """Allow rules the base branch's .claude/settings.json had and the blueprint's version on this branch lacks."""
    base_settings = _at(base, CLAUDE_SETTINGS)
    if base_settings is None or not CLAUDE_SETTINGS.is_file():
        return []
    theirs = set(json.loads(CLAUDE_SETTINGS.read_text(encoding="utf-8")).get("permissions", {}).get("allow", []))
    allow = json.loads(base_settings).get("permissions", {}).get("allow", [])
    return [rule for rule in dict.fromkeys(allow) if rule not in theirs]


def carry_over(base: str) -> list[str]:
    """Write what the project had into the counterparts the base branch does not have yet; return what was written."""
    written = []
    if _at(base, MARKDOWN_IGNORE) is None and (ignores := own_markdown_ignores(base)):
        header = MARKDOWN_IGNORE.read_text(encoding="utf-8") if MARKDOWN_IGNORE.is_file() else ""
        if header and not header.endswith("\n"):
            header += "\n"
        MARKDOWN_IGNORE.write_text(header + "".join(f"{line}\n" for line in ignores), encoding="utf-8")
        written.append(f"{MARKDOWN_IGNORE}: {', '.join(ignores)}")
    return written


def allow_rules_to_review(base: str) -> list[str]:
    """Allow rules to show rather than carry over, while the base branch has no project settings file yet.

    A rule the base branch had and the blueprint now lacks may be the project's own, or one the blueprint withdrew on
    purpose; written back unseen, the second would grant an agent again what the blueprint took away.
    """
    return own_allow_rules(base) if _at(base, PROJECT_SETTINGS) is None else []


def main(argv: list[str]) -> int:
    """Carry over against the base ref given as the only argument; say what was written and what to review."""
    for line in carry_over(argv[0]):
        print(f"carried {line}")
    for rule in allow_rules_to_review(argv[0]):
        print(f"review {rule}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
