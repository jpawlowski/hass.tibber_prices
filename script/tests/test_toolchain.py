"""Tests for script/setup/toolchain, which installs the tools mise.toml pins."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile

import pytest

SCRIPT_DIR = Path(__file__).parents[1]


@pytest.mark.unit
def test_own_machine_without_mise_falls_back_to_path(tmp_path: Path, system_path: str) -> None:
    """Outside an environment the project owns, a missing mise is reported, not installed."""
    repo = tmp_path / "repository"
    (repo / "script" / "setup").mkdir(parents=True)
    (repo / "script" / ".lib").mkdir()
    shutil.copy(SCRIPT_DIR / "setup" / "toolchain", repo / "script" / "setup" / "toolchain")
    for library in ("output.sh", "download.sh"):
        shutil.copy(SCRIPT_DIR / ".lib" / library, repo / "script" / ".lib" / library)
    (repo / "mise.toml").write_text('min_version = "2026.10.22"\n', encoding="utf-8")
    env = {key: value for key, value in os.environ.items() if key not in {"REMOTE_CONTAINERS", "CODESPACES"}}
    env.update({"HOME": str(tmp_path), "PATH": system_path, "MISE_DATA_DIR": str(tmp_path / "mise")})
    env.pop("CLAUDE_CODE_REMOTE", None)

    result = subprocess.run(
        ["bash", "script/setup/toolchain"], cwd=repo, capture_output=True, text=True, env=env, check=False
    )

    assert result.returncode == 0, result.stderr
    assert "mise not found" in result.stdout + result.stderr
    assert not (tmp_path / ".local" / "bin" / "mise").exists()


def _repository(tmp_path: Path, min_version: str) -> Path:
    """A repository holding only what script/setup/toolchain reads."""
    repo = tmp_path / "repository"
    (repo / "script" / "setup").mkdir(parents=True)
    (repo / "script" / ".lib").mkdir()
    shutil.copy(SCRIPT_DIR / "setup" / "toolchain", repo / "script" / "setup" / "toolchain")
    for library in ("output.sh", "download.sh"):
        shutil.copy(SCRIPT_DIR / ".lib" / library, repo / "script" / ".lib" / library)
    (repo / "mise.toml").write_text(f'min_version = "{min_version}"\n', encoding="utf-8")
    return repo


def _fake_mise(directory: Path, version: str) -> Path:
    """A mise that reports one version and accepts every subcommand, so no release is downloaded."""
    directory.mkdir(parents=True, exist_ok=True)
    binary = directory / "mise"
    binary.write_text(
        "#!/usr/bin/env bash\n"
        'if [[ ${1:-} == "--version" ]]; then\n'
        f'    echo "{version} linux-x64 (2026-01-01)"\n'
        "    exit 0\n"
        "fi\n"
        'if [[ ${1:-} == "env" ]]; then\n'
        '    echo "export STUB_MISE_ENV=1"\n'
        "    exit 0\n"
        "fi\n"
        'echo "$*" >>"${STUB_MISE_LOG:?}"\n',
        encoding="utf-8",
    )
    binary.chmod(0o755)
    return binary


def _environment(tmp_path: Path, repo: Path, system_path: str, mise_dir: Path | None) -> dict[str, str]:
    """The environment of someone's own machine, with the fake mise on PATH when there is one."""
    env = {key: value for key, value in os.environ.items() if key not in {"REMOTE_CONTAINERS", "CODESPACES"}}
    path = f"{mise_dir}:{system_path}" if mise_dir is not None else system_path
    env.update(
        {
            "HOME": str(tmp_path),
            "PATH": path,
            "MISE_DATA_DIR": str(tmp_path / "mise"),
            "STUB_MISE_LOG": str(repo / "mise-calls"),
        }
    )
    env.pop("CLAUDE_CODE_REMOTE", None)
    return env


@pytest.mark.unit
def test_outdated_mise_is_reported_on_your_own_machine(tmp_path: Path, system_path: str) -> None:
    """An installed mise below min_version is named in the warning, and nothing is downloaded.

    2026.9.1 against a required 2026.12.3 is the case a string comparison gets backwards: "9" sorts above "1", so a
    naive check would call the older mise current and leave `mise install` to fail with its own error instead.
    """
    repo = _repository(tmp_path, "2026.12.3")
    mise_dir = tmp_path / "stub-bin"
    _fake_mise(mise_dir, "2026.9.1")

    result = subprocess.run(
        ["bash", "script/setup/toolchain"],
        cwd=repo,
        capture_output=True,
        text=True,
        env=_environment(tmp_path, repo, system_path, mise_dir),
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "2026.9.1 is older than the 2026.12.3" in output
    assert not (tmp_path / ".local" / "bin" / "mise").exists()
    assert not (repo / "mise-calls").exists(), "no subcommand should run against an unusable mise"


@pytest.mark.unit
def test_current_mise_installs_the_tools(tmp_path: Path, system_path: str) -> None:
    """A mise at or above min_version is left alone and goes straight to installing the tools."""
    repo = _repository(tmp_path, "2026.12.3")
    mise_dir = tmp_path / "stub-bin"
    _fake_mise(mise_dir, "2026.12.4")

    result = subprocess.run(
        ["bash", "script/setup/toolchain"],
        cwd=repo,
        capture_output=True,
        text=True,
        env=_environment(tmp_path, repo, system_path, mise_dir),
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "is older than" not in output
    assert "install --yes" in (repo / "mise-calls").read_text(encoding="utf-8")


def _broken_mise(directory: Path) -> Path:
    """A mise on PATH that cannot run — a binary for the wrong libc, a dangling wrapper."""
    directory.mkdir(parents=True, exist_ok=True)
    binary = directory / "mise"
    binary.write_text(
        "#!/usr/bin/env bash\necho 'mise: error while loading shared libraries' >&2\nexit 127\n", encoding="utf-8"
    )
    binary.chmod(0o755)
    return binary


def _fake_release(tmp_path: Path, version: str) -> tuple[Path, str]:
    """A mise release tarball and its checksum, so install_mise_binary runs without the network."""
    binary = tmp_path / "release" / "mise" / "bin" / "mise"
    binary.parent.mkdir(parents=True)
    binary.write_text(
        f'#!/usr/bin/env bash\nif [[ ${{1:-}} == "--version" ]]; then\n    echo "{version} linux-x64 (2026-01-01)"\n'
        '    exit 0\nfi\nif [[ ${1:-} == "env" ]]; then\n    exit 0\nfi\nexit 0\n',
        encoding="utf-8",
    )
    binary.chmod(0o755)
    tarball = tmp_path / "mise.tar.gz"
    with tarfile.open(tarball, "w:gz") as archive:
        archive.add(binary, arcname="mise/bin/mise")
    return tarball, hashlib.sha256(tarball.read_bytes()).hexdigest()


def _serve_release_from_disk(repo: Path) -> None:
    """Override _download in the pre hook, which is sourced before install_mise_binary is defined."""
    hook = repo / "script" / "hooks" / "setup"
    hook.mkdir(parents=True)
    (hook / "toolchain.pre.sh").write_text(
        "_download() {\n"
        "    local name\n"
        '    name="$(basename "$1")"\n'
        '    if [[ $name == "SHASUMS256.txt" ]]; then\n'
        '        printf \'%s  ./%s\\n\' "$FAKE_SHA" "$FAKE_ASSET" >"$2"\n'
        "    else\n"
        '        FAKE_ASSET="$name"\n'
        '        cp "$FAKE_TARBALL" "$2"\n'
        "    fi\n"
        "}\n",
        encoding="utf-8",
    )


@pytest.mark.unit
def test_mise_that_cannot_run_reaches_the_install_path(tmp_path: Path, system_path: str) -> None:
    """A mise on PATH that exits non-zero must not kill the script through pipefail before it is dealt with."""
    repo = _repository(tmp_path, "2026.12.3")
    mise_dir = tmp_path / "stub-bin"
    _broken_mise(mise_dir)

    result = subprocess.run(
        ["bash", "script/setup/toolchain"],
        cwd=repo,
        capture_output=True,
        text=True,
        env=_environment(tmp_path, repo, system_path, mise_dir),
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "mise not found" in output, output


@pytest.mark.unit
@pytest.mark.parametrize(
    ("stub_first", "warns"),
    [(True, True), (False, False)],
    ids=["old mise earlier on PATH", "~/.local/bin earlier on PATH"],
)
def test_upgrade_warns_only_when_the_old_mise_still_wins(
    tmp_path: Path, system_path: str, stub_first: bool, warns: bool
) -> None:
    """The warning has to follow the PATH the callers inherit, not merely where the old binary sat."""
    repo = _repository(tmp_path, "2026.12.3")
    _serve_release_from_disk(repo)
    tarball, checksum = _fake_release(tmp_path, "2026.12.3")
    mise_dir = tmp_path / "stub-bin"
    _fake_mise(mise_dir, "2026.9.1")
    local_bin = tmp_path / ".local" / "bin"
    order = [mise_dir, local_bin] if stub_first else [local_bin, mise_dir]
    env = _environment(tmp_path, repo, system_path, None)
    env["PATH"] = os.pathsep.join([*(str(folder) for folder in order), system_path])
    env.update({"FAKE_TARBALL": str(tarball), "FAKE_SHA": checksum, "FAKE_ASSET": "", "CLAUDE_CODE_REMOTE": "true"})

    result = subprocess.run(
        ["bash", "script/setup/toolchain"], cwd=repo, capture_output=True, text=True, env=env, check=False
    )

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "mise installed to ~/.local/bin/mise" in output, output
    assert (local_bin / "mise").exists()
    assert ("is still the mise your shell and the other scripts resolve" in output) is warns, output


@pytest.mark.unit
def test_upgrade_in_place_is_silent_when_no_mise_resolves_on_the_inherited_path(
    tmp_path: Path, system_path: str
) -> None:
    """With ~/.local/bin off PATH, the upgraded binary is the only mise there is — use_mise_env falls back to it."""
    repo = _repository(tmp_path, "2026.12.3")
    _serve_release_from_disk(repo)
    tarball, checksum = _fake_release(tmp_path, "2026.12.3")
    local_bin = tmp_path / ".local" / "bin"
    _fake_mise(local_bin, "2026.9.1")
    env = _environment(tmp_path, repo, system_path, None)
    env.update({"FAKE_TARBALL": str(tarball), "FAKE_SHA": checksum, "FAKE_ASSET": "", "CLAUDE_CODE_REMOTE": "true"})

    result = subprocess.run(
        ["bash", "script/setup/toolchain"], cwd=repo, capture_output=True, text=True, env=env, check=False
    )

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "2026.9.1 is older than the 2026.12.3" in output
    assert "mise installed to ~/.local/bin/mise" in output
    assert "is still the mise your shell and the other scripts resolve" not in output, output


@pytest.mark.unit
def test_outdated_mise_names_the_binary_and_pins_the_self_update_version(tmp_path: Path, system_path: str) -> None:
    """A bare `mise self-update` is the route mise documents against, and it cannot reach a pin raised today."""
    repo = _repository(tmp_path, "2026.12.3")
    mise_dir = tmp_path / "stub-bin"
    binary = _fake_mise(mise_dir, "2026.9.1")

    result = subprocess.run(
        ["bash", "script/setup/toolchain"],
        cwd=repo,
        capture_output=True,
        text=True,
        env=_environment(tmp_path, repo, system_path, mise_dir),
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert str(binary) in output, output
    assert "mise self-update 2026.12.3" in output, output
