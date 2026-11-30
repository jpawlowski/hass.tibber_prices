"""
Add the project's own Claude Code allow rules to the gitignored ``.claude/settings.local.json``.

``.claude/settings.json`` belongs to the blueprint: template sync replaces it, and agents may not edit it. A project
keeps the rules its own scripts need in ``.claude/settings.project.json``, which template sync leaves alone, as
``{"permissions": {"allow": [...]}}`` and nothing else. Claude Code does not read that file, so
``script/setup/bootstrap`` runs this module and every maintainer and cloud session that bootstraps gets the rules.

Only ``permissions.allow`` is accepted, and the merge only adds: a rule already in the local file is not repeated,
nothing there is changed or removed, and a deny rule in ``.claude/settings.json`` still wins over any of them. A rule
later dropped from the project file stays in the local file until someone removes it by hand.

Invoked by script/setup/bootstrap; not intended to be run directly.
"""

import json
from pathlib import Path
import sys

PROJECT = Path(".claude/settings.project.json")
LOCAL = Path(".claude/settings.local.json")


class SettingsError(Exception):
    """A settings file this module cannot use; nothing has been written."""


def project_rules(path: Path = PROJECT) -> list[str]:
    """Return the allow rules of the project file, rejecting anything else it holds."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as err:
        msg = f"{path} is not valid JSON: {err}"
        raise SettingsError(msg) from err
    if not isinstance(data, dict) or set(data) - {"permissions"}:
        msg = f'{path} may only hold {{"permissions": {{"allow": [...]}}}}'
        raise SettingsError(msg)
    permissions = data.get("permissions", {})
    if not isinstance(permissions, dict) or set(permissions) - {"allow"}:
        msg = f"{path}: only permissions.allow is merged; deny, ask and other keys belong in .claude/settings.json"
        raise SettingsError(msg)
    rules = permissions.get("allow", [])
    if not isinstance(rules, list) or not all(isinstance(rule, str) and rule.strip() for rule in rules):
        msg = f"{path}: permissions.allow must be a list of rule strings"
        raise SettingsError(msg)
    return rules


def merge(project: Path = PROJECT, local: Path = LOCAL) -> list[str]:
    """Add the project's allow rules that the local file lacks, and return the ones added."""
    if not project.is_file():
        return []
    rules = project_rules(project)
    try:
        settings = json.loads(local.read_text(encoding="utf-8")) if local.is_file() else {}
    except json.JSONDecodeError as err:
        msg = f"{local} is not valid JSON, left as it is: {err}"
        raise SettingsError(msg) from err
    if not isinstance(settings, dict):
        msg = f"{local} is not a JSON object, left as it is"
        raise SettingsError(msg)
    permissions = settings.setdefault("permissions", {})
    allow = permissions.setdefault("allow", []) if isinstance(permissions, dict) else None
    if not isinstance(allow, list):
        msg = f"{local}: permissions.allow is not a list, left as it is"
        raise SettingsError(msg)
    added = [rule for rule in dict.fromkeys(rules) if rule not in allow]
    if added:
        allow.extend(added)
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    return added


def main() -> int:
    """Merge and report; a file this module cannot use fails the run without writing anything."""
    try:
        added = merge()
    except SettingsError as err:
        print(err, file=sys.stderr)
        return 1
    for rule in added:
        print(f"Allowed in {LOCAL}: {rule}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
