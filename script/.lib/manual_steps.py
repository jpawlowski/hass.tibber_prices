"""
Name the blueprint's manual steps this repository still has open.

Reads the list of the blueprint-update skill, runs the check of every step not listed under `skipped` in
.agents/blueprint-update.json, and reports those whose check fails. The checks are shell commands taken from that
Markdown file, so this executes whatever the file says.

With --ci the checks run without the runner's tokens and command files in their environment, and a check that needs
GitHub or this repository's development tools is reported as unchecked instead of run: without a token or an installed
toolchain its result would say nothing about the repository.

Invoked by script/manual-steps; not intended to be run directly.
"""

import json
import os
from pathlib import Path
import re
import subprocess
import sys

STEPS_FILE = Path(".agents/skills/blueprint-update/references/manual-steps.md")
STATE_FILE = Path(".agents/blueprint-update.json")
TIMEOUT = 120

HEADING = re.compile(r"^## (.*)$", re.MULTILINE)
STEP_ID = re.compile(r"`([a-z0-9-]+)`")
CHECK = re.compile(r"^\*\*Check:\*\* `(.+)`[ \t]*$", re.MULTILINE)
NEEDS_MORE_THAN_A_CHECKOUT = re.compile(
    r"(?<![\w./-])gh\s|script/(?:architecture-check|check|decisions|hassfest|lint|markdown|python|skills-check|spell"
    r"|test|type-check|yaml)"
)
RUNNER_VARIABLES = re.compile(r"^(?:ACTIONS_|GH_|GITHUB_|RUNNER_)")


def steps(text: str) -> list[tuple[str, str]]:
    """Return every step as its id and check command, in the order of the list."""
    headings = list(HEADING.finditer(text))
    found = []
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        step = STEP_ID.match(heading.group(1))
        if step is None:
            raise SystemExit(f"{STEPS_FILE}: no step id in the heading: {heading.group(1)}")
        check = CHECK.search(text, heading.end(), end)
        if check is None:
            raise SystemExit(f"{STEPS_FILE}: step {step.group(1)} has no check")
        found.append((step.group(1), check.group(1)))
    return found


def skipped() -> set[str]:
    """Return the ids this repository declined."""
    if not STATE_FILE.is_file():
        return set()
    return set(json.loads(STATE_FILE.read_text(encoding="utf-8")).get("skipped", []))


def passes(check: str, env: dict[str, str]) -> bool | None:
    """Run one check; None when it could not run to a result."""
    try:
        result = subprocess.run(
            ["bash", "-c", check],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            env=env,
            timeout=TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return None
    return None if result.returncode in (126, 127) else result.returncode == 0


def main(argv: list[str]) -> int:
    """Run the checks and print the open and unchecked steps."""
    unknown = [arg for arg in argv if arg not in ("--ci", "--ids")]
    if unknown:
        print(f"Unknown argument: {unknown[0]}", file=sys.stderr)
        return 2
    if Path("initialize.sh").exists():
        print("This is the blueprint or a copy not yet initialised; it has no manual steps.", file=sys.stderr)
        return 2
    ci = "--ci" in argv
    env = {name: value for name, value in os.environ.items() if not (ci and RUNNER_VARIABLES.match(name))}
    declined = skipped()
    opened: list[str] = []
    unchecked: list[str] = []
    # A repository that switched the blueprint-update skill off has no list.
    listed = STEPS_FILE.read_text(encoding="utf-8") if STEPS_FILE.is_file() else ""
    for step, check in steps(listed):
        if step in declined:
            continue
        result = None if ci and NEEDS_MORE_THAN_A_CHECKOUT.search(check) else passes(check, env)
        if result is None:
            unchecked.append(step)
        elif not result:
            opened.append(step)

    if "--ids" in argv:
        print(f"open={' '.join(opened)}")
        print(f"unchecked={' '.join(unchecked)}")
        return 0
    for title, found in (("Open", opened), ("Not checked here", unchecked)):
        if found:
            print(f"{title}:")
            print("".join(f"  {step}\n" for step in found), end="")
    if not opened:
        print("No open manual step")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
