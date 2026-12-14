"""
Keep the period calculation on the time service's clock and zone.

``coordinator/period_handlers/`` reads time only from the ``time`` service passed in, which carries the time-travel
offset and the Tibber home's zone. A function that reads the real clock or assumes Home Assistant's own zone breaks
time travel, or picks the wrong day where Home Assistant runs in UTC. Pure conversions such as ``dt_util.as_utc`` stay
allowed.

Ruff's banned-api cannot be scoped to one package without a nested ruff.toml, which the release would ship. Import
aliases and attribute chains are resolved; ``getattr`` with a string is not.

Sourced through script/hooks/architecture-check.post.sh. Takes files as arguments; without them it checks the package.
"""

import ast
from pathlib import Path
import sys

PACKAGE = Path("custom_components/tibber_prices/coordinator/period_handlers")
DT_UTIL = "homeassistant.util.dt"
BANNED = {
    f"{DT_UTIL}.now": "use time.now()",
    f"{DT_UTIL}.utcnow": "use time.now()",
    f"{DT_UTIL}.as_local": "use time.as_local()",
    f"{DT_UTIL}.start_of_local_day": "use time.start_of_local_day()",
    f"{DT_UTIL}.get_default_time_zone": "use time.time_zone",
    "datetime.datetime.now": "use time.now()",
    "datetime.datetime.utcnow": "use time.now()",
    "datetime.datetime.today": "use time.now()",
    "datetime.date.today": "use time.now().date()",
}


def _qualified(node: ast.expr, aliases: dict[str, str]) -> str | None:
    """Return the fully qualified name of a name or attribute chain, resolving import aliases."""
    if isinstance(node, ast.Name):
        return aliases.get(node.id)
    if isinstance(node, ast.Attribute) and (parent := _qualified(node.value, aliases)):
        return f"{parent}.{node.attr}"
    return None


def check(file: Path) -> list[str]:
    """Return one line per banned reference in a file."""
    tree = ast.parse(file.read_text(encoding="utf-8"), filename=str(file))
    aliases: dict[str, str] = {}
    findings: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    aliases[alias.asname] = alias.name
                else:
                    root = alias.name.split(".", maxsplit=1)[0]
                    aliases[root] = root
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                qualified = f"{node.module}.{alias.name}"
                aliases[alias.asname or alias.name] = qualified
                if qualified in BANNED:
                    findings.append((node.lineno, qualified))
    findings.extend(
        (node.lineno, qualified)
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and (qualified := _qualified(node, aliases)) in BANNED
    )
    return [f"  ✗ {file}:{line}  {name} — {BANNED[name]}" for line, name in sorted(set(findings))]


def main() -> int:
    """Check the given files, or every module of the package."""
    files = [Path(arg) for arg in sys.argv[1:]] or sorted(PACKAGE.rglob("*.py"))
    findings = [line for file in files for line in check(file)]
    for line in findings:
        print(line)
    if findings:
        print(f"\n{len(findings)} period clock finding(s): read time and zone from the time service.")
        return 1
    print(f"{len(files)} period handler file(s) read time only from the time service.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
