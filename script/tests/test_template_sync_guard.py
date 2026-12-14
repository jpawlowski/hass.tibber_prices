"""Tests for script/template-sync-guard, which keeps newer versions a template sync would lower."""

from pathlib import Path
import subprocess
import sys

import pytest

GUARD = Path(__file__).parents[1] / ".lib" / "version_guard.py"
RENOVATE_CONFIG = Path(__file__).parents[2] / ".github" / "renovate.json"
SHA_OLD = "a" * 40
SHA_NEW = "b" * 40


def _dry_run_task(node: str, renovate: str) -> str:
    """A mise task that brings its own tools in an inline table, as the blueprint's mise.toml writes it."""
    excludes = 'trust_policy_excludes = ["@yarnpkg/libzip@3.2.2"]'
    tools = f'node = "{node}", "npm:renovate" = {{ version = "{renovate}", {excludes} }}'
    return f"\n[tasks.renovate-dry-run]\ntools = {{ {tools} }}\n"


BASE = {
    "mise.toml": 'min_version = "2026.10.22"\n\n[tools]\npython = "3.14.9"\nuv = "0.14.0"\n'
    + _dry_run_task("24.24.0", "45.28.5"),
    "requirements_test.txt": "pytest-homeassistant==2026.11.4\n",
    "package.json": '{\n  "devDependencies": {\n    "prettier": "3.9.0",\n    "pyright": "1.1.408"\n  }\n}\n',
    ".devcontainer/devcontainer.json": (
        '{\n  "features": {\n    "ghcr.io/devcontainers-extra/features/mise:1": {\n'
        '      "version": "2026.10.22"\n    }\n  }\n}\n'
    ),
    ".github/workflows/lint.yml": (
        f"jobs:\n  a:\n    steps:\n      - uses: actions/checkout@{SHA_NEW} # v7.1.0\n"
        "      - uses: jdx/mise-action@" + SHA_NEW + " # v5.2.5\n        with:\n"
        "          # renovate: datasource=github-releases depName=jdx/mise\n"
        '          version: "2026.10.22"\n'
    ),
}

SYNCED = {
    "mise.toml": 'min_version = "2026.10.1"\n\n[tools]\npython = "3.14.9"\nuv = "0.13.7"\nfd = "10.5.0"\n'
    + _dry_run_task("24.23.0", "45.14.2"),
    "requirements_test.txt": "pytest-homeassistant==2026.11.2\n",
    "package.json": '{\n  "devDependencies": {\n    "prettier": "3.8.2",\n    "pyright": "1.1.409"\n  }\n}\n',
    ".devcontainer/devcontainer.json": (
        '{\n  "features": {\n    "ghcr.io/devcontainers-extra/features/mise:1": {\n'
        '      "version": "2026.9.30"\n    }\n  }\n}\n'
    ),
    ".github/workflows/lint.yml": (
        f"jobs:\n  a:\n    steps:\n      - uses: actions/checkout@{SHA_OLD} # v7.0.1\n"
        "      - uses: jdx/mise-action@" + SHA_NEW + " # v5.2.5\n        with:\n"
        "          # renovate: datasource=github-releases depName=jdx/mise\n"
        '          version: "2026.10.1"\n'
    ),
}


def _write(root: Path, files: dict[str, str]) -> None:
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


@pytest.fixture
def synced(tmp_path: Path) -> Path:
    """A repository whose committed state is BASE and whose working tree holds the sync's SYNCED."""
    for command in (
        ["git", "init", "--quiet", "--initial-branch=main"],
        ["git", "config", "user.email", "test@example.com"],
        ["git", "config", "user.name", "Guard Test"],
    ):
        subprocess.run(command, cwd=tmp_path, check=True)
    _write(tmp_path, {**BASE, ".github/renovate.json": RENOVATE_CONFIG.read_text(encoding="utf-8")})
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "test: base"], cwd=tmp_path, check=True)
    _write(tmp_path, SYNCED)
    return tmp_path


def _guard(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(GUARD), "HEAD", *args], cwd=root, capture_output=True, text=True, check=False
    )


def _read(root: Path, relative: str) -> str:
    return (root / relative).read_text(encoding="utf-8")


@pytest.mark.unit
def test_restores_every_lowered_pin(synced: Path) -> None:
    """Each format gets back the repository's own, higher version; everything else stays as synced."""
    result = _guard(synced)

    assert result.returncode == 0, result.stderr
    mise = _read(synced, "mise.toml")
    # Two readers find min_version; restoring both would leave a stray quote behind.
    assert mise.startswith('min_version = "2026.10.22"\n')
    assert 'uv = "0.14.0"' in mise
    assert 'fd = "10.5.0"' in mise
    assert "==2026.11.4" in _read(synced, "requirements_test.txt")
    package = _read(synced, "package.json")
    assert '"prettier": "3.9.0"' in package
    assert '"pyright": "1.1.409"' in package
    assert '"version": "2026.10.22"' in _read(synced, ".devcontainer/devcontainer.json")
    workflow = _read(synced, ".github/workflows/lint.yml")
    assert f"actions/checkout@{SHA_NEW} # v7.1.0" in workflow
    assert 'version: "2026.10.22"' in workflow


@pytest.mark.unit
def test_reports_what_it_kept(synced: Path) -> None:
    """The Markdown report names every restored pin with both versions."""
    result = _guard(synced)

    assert "| `mise.toml` | `uv` | 0.13.7 | 0.14.0 |" in result.stdout
    assert "| `.github/workflows/lint.yml` | `actions/checkout` | v7.0.1 | v7.1.0 |" in result.stdout
    assert "pyright" not in result.stdout


@pytest.mark.unit
def test_check_mode_changes_nothing(synced: Path) -> None:
    """--check reports and fails without touching a file."""
    result = _guard(synced, "--check")

    assert result.returncode == 1
    assert "would keep" in result.stdout
    assert _read(synced, "mise.toml") == SYNCED["mise.toml"]


@pytest.mark.unit
def test_silent_when_nothing_is_lowered(synced: Path) -> None:
    """A sync that only raises versions passes without a report."""
    _write(synced, BASE)

    result = _guard(synced, "--check")

    assert result.returncode == 0
    assert result.stdout == ""


@pytest.mark.unit
def test_each_occurrence_is_compared_on_its_own(synced: Path) -> None:
    """Two jobs pinning one action at different versions keep their own; only the lowered one is restored."""
    base = f"jobs:\n  a:\n    steps:\n      - uses: actions/checkout@{SHA_OLD} # v6.0.0\n      - uses: actions/checkout@{SHA_NEW} # v7.1.0\n"
    lowered = f"jobs:\n  a:\n    steps:\n      - uses: actions/checkout@{SHA_OLD} # v6.0.0\n      - uses: actions/checkout@{SHA_OLD} # v7.0.1\n"
    _write(synced, {".github/workflows/two.yml": base})
    subprocess.run(["git", "add", "."], cwd=synced, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "test: two jobs"], cwd=synced, check=True)
    _write(synced, {**SYNCED, ".github/workflows/two.yml": lowered})

    _guard(synced)

    workflow = _read(synced, ".github/workflows/two.yml")
    assert f"actions/checkout@{SHA_OLD} # v6.0.0" in workflow
    assert f"actions/checkout@{SHA_NEW} # v7.1.0" in workflow


@pytest.mark.unit
def test_a_release_replaces_its_pre_release(synced: Path) -> None:
    """A beta pinned here is not kept over the stable release the template moves to."""
    _write(synced, {"requirements_test.txt": "pytest-homeassistant==2026.12.0b1\n"})
    subprocess.run(["git", "commit", "--quiet", "-am", "test: beta"], cwd=synced, check=True)
    _write(synced, {**SYNCED, "requirements_test.txt": "pytest-homeassistant==2026.12.0\n"})

    _guard(synced)

    assert "==2026.12.0\n" in _read(synced, "requirements_test.txt")


@pytest.mark.unit
def test_a_renamed_package_is_neither_restored_nor_dropped(synced: Path) -> None:
    """A pin under a new package name is new, not lower, so the old name does not come back."""
    _write(synced, {"requirements_test.txt": "pytest-homeassistant-custom-component==0.13.375\n"})
    subprocess.run(["git", "commit", "--quiet", "-am", "test: old package"], cwd=synced, check=True)
    _write(synced, {**SYNCED, "requirements_test.txt": "pytest-homeassistant==2026.11.2\n"})

    _guard(synced)

    assert _read(synced, "requirements_test.txt") == "pytest-homeassistant==2026.11.2\n"


@pytest.mark.unit
def test_restores_pins_inside_inline_tables(synced: Path) -> None:
    """A task's own tools are pins too, the nested ``{ version = "…" }`` form included."""
    result = _guard(synced)

    mise = _read(synced, "mise.toml")
    assert _dry_run_task("24.24.0", "45.28.5") in mise
    assert "| `mise.toml` | `node` | 24.23.0 | 24.24.0 |" in result.stdout
    assert "| `mise.toml` | `npm:renovate` | 45.14.2 | 45.28.5 |" in result.stdout


@pytest.mark.unit
@pytest.mark.parametrize("path", ["mise.devcontainer.toml", ".config/mise/conf.d/extra.toml"])
def test_mise_pins_are_compared_within_their_table(synced: Path, path: str) -> None:
    """A tool the template adds elsewhere does not shift which pins of the same name are compared."""
    base = '[tools.node]\nversion = "24.1.0"\n\n[tools.uv]\nversion = "0.14.0"\n' + _dry_run_task("24.24.0", "45.28.5")
    _write(synced, {path: base})
    subprocess.run(["git", "add", "."], cwd=synced, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "test: tables"], cwd=synced, check=True)
    new_table = '[tools]\nnode = "22.0.0"\n\n'
    lowered = '[tools.node]\nversion = "24.0.0"\n\n[tools.uv]\nversion = "0.14.0"\n' + _dry_run_task(
        "24.23.0", "45.28.5"
    )
    _write(synced, {path: new_table + lowered})

    _guard(synced)

    assert _read(synced, path) == new_table + base


@pytest.mark.unit
def test_a_commented_example_is_not_a_pin(synced: Path) -> None:
    """An inline table in a comment does not shift which pins are compared."""
    header = "[tasks.renovate-dry-run]\n"
    commented = SYNCED["mise.toml"].replace(header, header + '# e.g. tools = { node = "20.0.0" }\n')
    _write(synced, {"mise.toml": commented})

    _guard(synced)

    assert '\ntools = { node = "24.24.0"' in _read(synced, "mise.toml")


@pytest.mark.unit
@pytest.mark.parametrize(
    ("key", "name"),
    [("'npm:prettier'", "npm:prettier"), ('tools."npm:prettier"', "tools.npm:prettier")],
)
def test_restores_a_pin_under_a_quoted_key(synced: Path, key: str, name: str) -> None:
    """A TOML key quoted with either mark, or dotted with a quoted part, names a pin like any other."""
    _write(synced, {"mise.toml": f'{key} = "3.9.0"\n'})
    subprocess.run(["git", "commit", "--quiet", "-am", "test: quoted key"], cwd=synced, check=True)
    _write(synced, {**SYNCED, "mise.toml": f'{key} = "3.8.2"\n'})

    result = _guard(synced)

    assert _read(synced, "mise.toml") == f'{key} = "3.9.0"\n'
    assert f"| `mise.toml` | `{name}` | 3.8.2 | 3.9.0 |" in result.stdout
