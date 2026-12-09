"""Tests for script/.lib/agent_cli.sh, which runs a one-shot prompt through an installed, signed-in agent CLI."""

from pathlib import Path
import shutil
import subprocess

import pytest

LIB = Path(__file__).parents[1] / ".lib" / "agent_cli.sh"

# Answers the sign-in checks from STUB_SIGNED_IN, echoes every other call, what it was told about mise's configs and
# dotenv file, and its stdin.
STUB = """#!/usr/bin/env bash
name="$(basename "$0")"
signed_in=0
[[ " ${STUB_SIGNED_IN:-} " == *" $name "* ]] && signed_in=1
case "$name $1 $2" in
"claude auth status") [[ $signed_in == 1 ]] && echo '{"loggedIn": true}' || echo '{"loggedIn": false}'; exit 0 ;;
"codex login status") [[ $signed_in == 1 ]] && exit 0 || exit 1 ;;
"opencode auth list") [[ $signed_in == 1 ]] && echo "anthropic oauth" || echo "No authenticated integrations"; exit 0 ;;
esac
[[ $name == codex && "$*" == *"mcp list --json" ]] && echo '[]' && exit 0
echo "$name $*"
echo "cwd: $PWD"
echo "mise ignores: ${MISE_IGNORED_CONFIG_PATHS-}"
echo "mise env file: ${MISE_ENV_FILE-unset}"
for arg in "$@"; do
    case "$prev" in --output-last-message) echo "codex answer" >"$arg" ;; esac
    prev="$arg"
done
[[ -t 0 ]] || sed 's/^/stdin: /'
"""


def _bin(tmp_path: Path, *names: str) -> Path:
    folder = tmp_path / "bin"
    folder.mkdir(exist_ok=True)
    jq = shutil.which("jq")
    assert jq is not None
    (folder / "jq").symlink_to(jq)
    bash = shutil.which("bash")
    assert bash is not None
    (folder / "bash").symlink_to(bash)
    for name in names:
        stub = folder / name
        stub.write_text(STUB, encoding="utf-8")
        stub.chmod(0o755)
    return folder


def _ignored(result: subprocess.CompletedProcess[str]) -> str:
    return result.stdout.split("mise ignores: ")[1].splitlines()[0]


def _cwd(result: subprocess.CompletedProcess[str]) -> str:
    return result.stdout.split("cwd: ")[1].splitlines()[0]


def _run(tmp_path: Path, folder: Path, script: str, **env: str) -> subprocess.CompletedProcess[str]:
    (tmp_path / "prompt.md").write_text("Write the notes\n", encoding="utf-8")
    return subprocess.run(
        ["bash", "-c", f'source "{LIB}"; {script}'],
        cwd=tmp_path,
        env={"PATH": f"{folder}:/usr/bin:/bin", "HOME": str(tmp_path), **env},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.unit
def test_auto_skips_clis_that_are_not_signed_in(tmp_path: Path) -> None:
    """With every CLI installed, the first one signed in wins — not merely the first one installed."""
    folder = _bin(tmp_path, "claude", "codex", "copilot", "opencode")

    result = _run(tmp_path, folder, 'agent_resolve && echo "$AGENT_NAME"', STUB_SIGNED_IN="codex opencode")

    assert result.stdout.strip() == "codex"


@pytest.mark.unit
def test_the_session_it_runs_in_comes_first(tmp_path: Path) -> None:
    """Inside a Claude Code session, its own CLI is taken even when another one would come first."""
    folder = _bin(tmp_path, "claude", "codex")

    result = _run(tmp_path, folder, 'agent_resolve && echo "$AGENT_NAME"', CLAUDECODE="1", STUB_SIGNED_IN="codex")

    assert result.stdout.strip() == "claude"


@pytest.mark.unit
def test_copilot_is_the_fallback_when_nothing_else_is_signed_in(tmp_path: Path) -> None:
    """Copilot cannot report its sign-in without a request, so it is tried after every CLI that can."""
    folder = _bin(tmp_path, "claude", "copilot")

    result = _run(tmp_path, folder, 'agent_resolve && echo "$AGENT_NAME"')

    assert result.stdout.strip() == "copilot"


@pytest.mark.unit
def test_nothing_signed_in_names_how_to_sign_in(tmp_path: Path) -> None:
    """The failure lists each installed CLI with its own sign-in command."""
    folder = _bin(tmp_path, "claude", "codex", "opencode")

    result = _run(tmp_path, folder, "agent_resolve")

    assert result.returncode == 1
    assert "codex: codex login" in result.stderr
    assert "opencode: opencode auth login" in result.stderr
    assert "claude: run claude and type /login" in result.stderr


@pytest.mark.unit
def test_any_takes_the_first_installed_for_a_session(tmp_path: Path) -> None:
    """An interactive session lets the user sign in there, so --any does not ask."""
    folder = _bin(tmp_path, "codex", "opencode")

    result = _run(tmp_path, folder, 'agent_resolve --any && echo "$AGENT_NAME"')

    assert result.stdout.strip() == "codex"


@pytest.mark.parametrize(
    ("cli", "signed_in", "message"),
    [
        pytest.param("codex", "", "it is not signed in — codex login", id="named-but-signed-out"),
        pytest.param("opencode", "opencode", "opencode is not installed", id="named-but-missing"),
    ],
)
@pytest.mark.unit
def test_a_named_cli_never_falls_back_to_another(tmp_path: Path, cli: str, signed_in: str, message: str) -> None:
    """Asking for one CLI fails with the reason rather than quietly using a different one."""
    folder = _bin(tmp_path, "claude", "codex")

    result = _run(tmp_path, folder, "agent_resolve", AGENT_CLI=cli, STUB_SIGNED_IN=f"claude {signed_in}")

    assert result.returncode == 1
    assert message in result.stderr


@pytest.mark.parametrize(
    ("cli", "expected"),
    [
        pytest.param("claude", "claude --print --tools  --model m1", id="claude"),
        pytest.param(
            "copilot",
            "copilot --silent --no-custom-instructions --deny-tool=write --deny-tool=shell --model m1",
            id="copilot",
        ),
        pytest.param("opencode", "opencode run --agent plan --archived --model m1 --file /", id="opencode"),
    ],
)
@pytest.mark.unit
def test_prompt_passes_each_clis_flags_and_the_model(tmp_path: Path, cli: str, expected: str) -> None:
    """Each CLI gets its own non-interactive flags, and AGENT_MODEL when it is set."""
    folder = _bin(tmp_path, cli)

    result = _run(
        tmp_path, folder, "agent_resolve && agent_prompt prompt.md", AGENT_CLI=cli, AGENT_MODEL="m1", STUB_SIGNED_IN=cli
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(expected)


@pytest.mark.unit
def test_codex_prints_only_its_last_message(tmp_path: Path) -> None:
    """Codex exec logs its progress; only the final answer reaches the caller."""
    folder = _bin(tmp_path, "codex")

    result = _run(tmp_path, folder, "agent_resolve && agent_prompt prompt.md", STUB_SIGNED_IN="codex")

    assert result.returncode == 0, result.stderr
    assert result.stdout == "codex answer\n"


@pytest.mark.unit
def test_no_model_leaves_the_clis_default(tmp_path: Path) -> None:
    """An unset AGENT_MODEL passes no --model at all."""
    folder = _bin(tmp_path, "claude")

    result = _run(tmp_path, folder, "agent_resolve && agent_prompt prompt.md", STUB_SIGNED_IN="claude")

    assert "--model" not in result.stdout
    assert "stdin: Write the notes" in result.stdout


@pytest.mark.unit
def test_prompt_runs_outside_the_repository(tmp_path: Path) -> None:
    """The CLI starts in an empty directory, so it loads none of the repository's agent instructions or hooks."""
    folder = _bin(tmp_path, "claude")

    result = _run(tmp_path, folder, "agent_resolve && agent_prompt prompt.md", STUB_SIGNED_IN="claude")

    assert result.returncode == 0, result.stderr
    assert f"cwd: {tmp_path}\n" not in result.stdout
    assert "stdin: Write the notes" in result.stdout


@pytest.mark.unit
def test_a_github_token_alone_does_not_count_as_copilot_sign_in(tmp_path: Path) -> None:
    """GH_TOKEN is set for gh or CI without Copilot access, so a CLI that reports its sign-in goes first."""
    folder = _bin(tmp_path, "copilot", "opencode")

    result = _run(tmp_path, folder, 'agent_resolve && echo "$AGENT_NAME"', GH_TOKEN="x", STUB_SIGNED_IN="opencode")

    assert result.stdout.strip() == "opencode"


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        pytest.param({"AI_AGENT": "codex_cli"}, "codex", id="ai-agent-names-the-session"),
        pytest.param({"COPILOT_GITHUB_TOKEN": "t"}, "copilot", id="a-key-wins-before-any-probe"),
    ],
)
@pytest.mark.unit
def test_cheap_signals_come_before_sign_in_probes(tmp_path: Path, env: dict[str, str], expected: str) -> None:
    """The session marker and a key in the environment decide without starting any CLI."""
    folder = _bin(tmp_path, "claude", "codex", "copilot")

    result = _run(tmp_path, folder, 'agent_resolve && echo "$AGENT_NAME"', STUB_SIGNED_IN="claude", **env)

    assert result.stdout.strip() == expected


@pytest.mark.unit
def test_copilot_model_still_applies_to_copilot(tmp_path: Path) -> None:
    """COPILOT_MODEL keeps working for copilot when AGENT_MODEL is unset, and for no other CLI."""
    folder = _bin(tmp_path, "copilot")

    result = _run(tmp_path, folder, 'agent_resolve && echo "$AGENT_MODEL"', AGENT_CLI="copilot", COPILOT_MODEL="m2")

    assert result.stdout.strip() == "m2"


@pytest.mark.unit
def test_other_never_takes_the_sessions_own_cli(tmp_path: Path) -> None:
    """Inside a Claude Code session, --other skips claude even when it is the only one signed in besides codex."""
    folder = _bin(tmp_path, "claude", "codex")

    result = _run(
        tmp_path, folder, 'agent_resolve --other && echo "$AGENT_NAME"', CLAUDECODE="1", STUB_SIGNED_IN="claude codex"
    )

    assert result.stdout.strip() == "codex"


@pytest.mark.unit
def test_other_refuses_a_named_cli_that_is_the_sessions_own(tmp_path: Path) -> None:
    """AGENT_CLI naming the session's own CLI is not a second opinion, so --other fails instead of using it."""
    folder = _bin(tmp_path, "claude", "codex")

    result = _run(
        tmp_path, folder, "agent_resolve --other", AGENT_CLI="claude", CLAUDECODE="1", STUB_SIGNED_IN="claude"
    )

    assert result.returncode == 1
    assert "the CLI this session runs in" in result.stderr


@pytest.mark.unit
def test_other_with_only_the_sessions_cli_installed_says_so(tmp_path: Path) -> None:
    """When nothing but the session's own CLI is installed, the failure names it."""
    folder = _bin(tmp_path, "claude")

    result = _run(tmp_path, folder, "agent_resolve --other", CLAUDECODE="1", STUB_SIGNED_IN="claude")

    assert result.returncode == 1
    assert "other than claude" in result.stderr


@pytest.mark.parametrize(
    ("cli", "expected"),
    [
        pytest.param(
            "claude",
            "claude --print --restricted --strict-mcp-config --setting-sources user --permission-mode dontAsk "
            "--tools Read,Grep,Glob --model m1 --allowedTools Read Grep Glob",
            id="claude",
        ),
        pytest.param(
            "copilot",
            "copilot --silent --trust-folder --deny-tool=write --deny-tool=shell --model m1",
            id="copilot",
        ),
        pytest.param("opencode", "opencode run --agent plan --archived --model m1 --file /", id="opencode"),
    ],
)
@pytest.mark.unit
def test_review_runs_in_the_repository_restricted(tmp_path: Path, cli: str, expected: str) -> None:
    """A reviewer starts in the directory it reviews, with its CLI's restricting flags and AGENT_MODEL."""
    folder = _bin(tmp_path, cli)
    (tmp_path / "repo").mkdir()

    result = _run(
        tmp_path,
        folder,
        "agent_resolve && agent_review repo prompt.md",
        AGENT_CLI=cli,
        AGENT_MODEL="m1",
        STUB_SIGNED_IN=cli,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(expected)
    assert f"cwd: {tmp_path / 'repo'}\n" in result.stdout


@pytest.mark.unit
def test_codex_reviews_in_the_directory_in_a_read_only_sandbox(tmp_path: Path) -> None:
    """Codex starts in the directory with a read-only sandbox, and only its last message is printed."""
    folder = _bin(tmp_path, "codex")
    (tmp_path / "repo").mkdir()
    log = tmp_path / "calls"
    (folder / "codex").write_text(
        STUB.replace('echo "$name $*"', f'echo "$name $* @ $PWD" >>"{log}"; echo "$name $*"'), encoding="utf-8"
    )

    result = _run(tmp_path, folder, "agent_resolve && agent_review repo prompt.md", STUB_SIGNED_IN="codex")

    assert result.returncode == 0, result.stderr
    assert result.stdout == "codex answer\n"
    call = log.read_text()
    options = (
        "--sandbox read-only --skip-git-repo-check --disable apps --disable plugins -c project_doc_max_bytes=65536"
    )
    assert f"codex exec {options} --output-last-message" in call
    assert call.rstrip().endswith(f"@ {tmp_path / 'repo'}")


BLOCKED_CODEX = """#!/usr/bin/env bash
case "$1 $2" in "login status") exit 0 ;; esac
[[ "$*" == *"mcp list --json" ]] && echo '[]' && exit 0
echo "$*" >>"$HOME/codex.calls"
[[ $1 == sandbox && -n ${STUB_SANDBOX_OK:-} ]] && exit 0
for arg in "$@"; do
    case "$prev" in --output-last-message) echo "Review blocked: I could not read any file." >"$arg" ;; esac
    prev="$arg"
done
echo "exec: bwrap: No permissions to create a new namespace" >&2
"""


def _blocked_codex(tmp_path: Path, script: str, **env: str) -> subprocess.CompletedProcess[str]:
    """Run script with a codex whose sandbox reports the bubblewrap namespace error, and a review folder."""
    folder = _bin(tmp_path)
    (folder / "codex").write_text(BLOCKED_CODEX, encoding="utf-8")
    (folder / "codex").chmod(0o755)
    (tmp_path / "export").mkdir()
    return _run(tmp_path, folder, f"agent_resolve && {script}", AGENT_CLI="codex", **env)


@pytest.mark.unit
def test_a_blocked_sandbox_stops_the_review_before_the_model_runs(tmp_path: Path) -> None:
    """Without user namespaces Codex reads nothing; the probe costs no quota and the review never starts."""
    result = _blocked_codex(tmp_path, "agent_review export prompt.md")

    assert result.returncode == 1
    assert "cannot start its read-only sandbox" in result.stderr
    calls = (tmp_path / "codex.calls").read_text(encoding="utf-8").splitlines()
    assert [call.split()[0] for call in calls] == ["sandbox"]


@pytest.mark.unit
def test_a_sandbox_failure_during_the_review_still_fails_it(tmp_path: Path) -> None:
    """Where the probe passes but the review's own reads hit the sandbox error, the refusal is not a review."""
    result = _blocked_codex(tmp_path, "agent_review export prompt.md", STUB_SANDBOX_OK="1")

    assert result.returncode == 1
    assert "Review blocked" not in result.stdout


@pytest.mark.unit
def test_a_codex_prompt_needs_no_sandbox(tmp_path: Path) -> None:
    """A prompt reads no files, so the same sandbox failure does not stop it."""
    result = _blocked_codex(tmp_path, "agent_prompt prompt.md")

    assert result.returncode == 0, result.stderr


@pytest.mark.unit
def test_a_review_tells_mise_to_ignore_the_directory_it_reviews(tmp_path: Path) -> None:
    """A CLI installed as a mise shim refuses an unknown config, so the reviewed directory's are ignored."""
    folder = _bin(tmp_path, "claude")
    (tmp_path / "repo").mkdir()

    result = _run(tmp_path, folder, "agent_resolve && agent_review repo prompt.md", STUB_SIGNED_IN="claude")

    assert result.returncode == 0, result.stderr
    assert _ignored(result) == str(tmp_path / "repo")


@pytest.mark.unit
def test_a_prompt_ignores_the_work_directory_only_it_knows(tmp_path: Path) -> None:
    """The prompt's directory is made in here and never returned, so no caller could name it."""
    folder = _bin(tmp_path, "claude")

    result = _run(tmp_path, folder, "agent_resolve && agent_prompt prompt.md", STUB_SIGNED_IN="claude")

    assert result.returncode == 0, result.stderr
    assert _ignored(result) == _cwd(result)
    assert _ignored(result) != str(tmp_path)


@pytest.mark.unit
def test_an_ignore_list_the_developer_set_is_kept(tmp_path: Path) -> None:
    """The directory is appended to what the environment already ignores, never put in its place."""
    folder = _bin(tmp_path, "claude")
    (tmp_path / "repo").mkdir()

    result = _run(
        tmp_path,
        folder,
        "agent_resolve && agent_review repo prompt.md",
        STUB_SIGNED_IN="claude",
        MISE_IGNORED_CONFIG_PATHS="/opt/elsewhere",
    )

    assert result.returncode == 0, result.stderr
    assert _ignored(result) == f"/opt/elsewhere:{tmp_path / 'repo'}"


@pytest.mark.unit
def test_the_directory_is_ignored_with_no_mise_on_path(tmp_path: Path) -> None:
    """A shim is a symlink to the mise binary, so it refuses an unknown config with no mise on PATH to find."""
    folder = _bin(tmp_path, "claude")
    (tmp_path / "repo").mkdir()
    assert not shutil.which("mise", path=f"{folder}:/usr/bin:/bin")

    result = _run(tmp_path, folder, "agent_resolve && agent_review repo prompt.md", STUB_SIGNED_IN="claude")

    assert result.returncode == 0, result.stderr
    assert _ignored(result) == str(tmp_path / "repo")


@pytest.mark.unit
def test_the_ignore_list_does_not_outlive_the_call(tmp_path: Path) -> None:
    """It belongs to the CLI's invocation, so it reaches no later command and does not grow over two calls."""
    folder = _bin(tmp_path, "claude")
    (tmp_path / "repo").mkdir()

    result = _run(
        tmp_path,
        folder,
        "agent_resolve && agent_review repo prompt.md && agent_review repo prompt.md"
        ' && echo "after: ${MISE_IGNORED_CONFIG_PATHS-unset}"',
        STUB_SIGNED_IN="claude",
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.count(f"mise ignores: {tmp_path / 'repo'}\n") == 2
    assert "after: unset" in result.stdout


# Signed in to every CLI, and its whole answer is ANSWER: a CLI that starts and may answer nothing.
QUIET = """#!/usr/bin/env bash
case "$1 $2" in
"login status") exit 0 ;;
"auth list") echo "anthropic oauth"; exit 0 ;;
"auth status") echo '{"loggedIn": true}'; exit 0 ;;
esac
[[ $1 == sandbox ]] && exit 0
[[ "$*" == *"mcp list --json" ]] && echo '[]' && exit 0
for arg in "$@"; do
    case "$prev" in --output-last-message) printf '%s' "$ANSWER" >"$arg"; exit 0 ;; esac
    prev="$arg"
done
printf '%s' "$ANSWER"
"""


def _quiet(tmp_path: Path, cli: str, answer: str, script: str) -> subprocess.CompletedProcess[str]:
    """Run script with a CLI whose whole answer is answer, and a folder to review."""
    folder = _bin(tmp_path)
    (folder / cli).write_text(QUIET, encoding="utf-8")
    (folder / cli).chmod(0o755)
    (tmp_path / "export").mkdir(exist_ok=True)
    return _run(tmp_path, folder, f"agent_resolve && {script}", AGENT_CLI=cli, ANSWER=answer)


@pytest.mark.parametrize("cli", ["claude", "codex", "copilot", "opencode"])
@pytest.mark.parametrize("answer", [pytest.param("", id="empty"), pytest.param("\n  \t\n", id="whitespace-only")])
@pytest.mark.unit
def test_an_answer_with_no_content_fails_the_run(tmp_path: Path, cli: str, answer: str) -> None:
    """A report holding nothing reads like a review that found nothing, so the CLI's silence has to fail."""
    result = _quiet(tmp_path, cli, answer, "agent_review export prompt.md")

    assert result.returncode != 0
    assert f"{cli} started but answered nothing" in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize("cli", ["claude", "codex", "copilot", "opencode"])
@pytest.mark.unit
def test_a_short_answer_still_passes(tmp_path: Path, cli: str) -> None:
    """A clean review says no more than "No findings.", so no length threshold may reject it."""
    result = _quiet(tmp_path, cli, "No findings.\n", "agent_review export prompt.md")

    assert result.returncode == 0, result.stderr
    assert result.stdout == "No findings.\n"


@pytest.mark.unit
def test_a_prompt_with_no_answer_fails_too(tmp_path: Path) -> None:
    """Release notes come from agent_prompt, where an empty answer would silently blank them."""
    result = _quiet(tmp_path, "claude", "", "agent_prompt prompt.md")

    assert result.returncode != 0
    assert "claude started but answered nothing" in result.stderr


@pytest.mark.unit
def test_a_review_switches_mise_env_file_off_for_its_call_only(tmp_path: Path) -> None:
    """The reviewed head's dotenv file would reach a shimmed CLI, so a review overrides the developer's env_file."""
    folder = _bin(tmp_path, "claude")
    (tmp_path / "repo").mkdir()

    result = _run(
        tmp_path,
        folder,
        'agent_resolve && agent_review repo prompt.md && echo "after: $MISE_ENV_FILE"',
        STUB_SIGNED_IN="claude",
        MISE_ENV_FILE=".env",
    )

    assert result.returncode == 0, result.stderr
    assert "mise env file: \n" in result.stdout
    assert "after: .env\n" in result.stdout


def _plant(folder: Path, name: str) -> None:
    """Put an executable in the reviewed directory that says it ran, as a branch under review could."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text("#!/bin/sh\necho PLANTED\n", encoding="utf-8")
    (folder / name).chmod(0o755)


@pytest.mark.parametrize(
    ("entry", "planted_in"),
    [
        pytest.param(".", ".", id="dot"),
        pytest.param("", ".", id="empty"),
        pytest.param("node_modules/.bin", "node_modules/.bin", id="relative-folder"),
    ],
)
@pytest.mark.parametrize(
    "planted",
    [
        pytest.param("claude", id="as-the-cli"),
        pytest.param("bash", id="as-the-interpreter-of-the-cli"),
    ],
)
@pytest.mark.unit
def test_a_review_runs_nothing_from_the_directory_it_reviews(
    tmp_path: Path, entry: str, planted_in: str, planted: str
) -> None:
    """A relative PATH entry is looked up where the CLI starts, so neither it nor the CLI's own lookups keep one."""
    folder = _bin(tmp_path, "claude")
    _plant(tmp_path / "repo" / planted_in, planted)

    result = _run(
        tmp_path,
        folder,
        "agent_resolve && agent_review repo prompt.md",
        PATH=f"{entry}:{folder}:/usr/bin:/bin",
        STUB_SIGNED_IN="claude",
    )

    assert result.returncode == 0, result.stderr
    assert "PLANTED" not in result.stdout
    assert result.stdout.startswith("claude --print")


@pytest.mark.unit
def test_a_cli_reachable_only_through_a_relative_entry_is_not_installed(tmp_path: Path) -> None:
    """The caller's directory is a checkout too, so a relative entry finds no CLI there either."""
    folder = _bin(tmp_path)
    _plant(tmp_path / "node_modules" / ".bin", "claude")

    result = _run(
        tmp_path, folder, "agent_resolve --any", PATH=f"node_modules/.bin:{folder}:/usr/bin:/bin", AGENT_CLI="claude"
    )

    assert result.returncode == 1
    assert "claude is not installed" in result.stderr


@pytest.mark.unit
def test_the_chosen_cli_is_an_absolute_path_and_path_stays_the_callers(tmp_path: Path) -> None:
    """AGENT_BIN names one file wherever it is run from, and the trimmed PATH ends with the call."""
    folder = _bin(tmp_path, "claude")
    (tmp_path / "repo").mkdir()
    path = f".:{folder}:/usr/bin:/bin"

    result = _run(
        tmp_path,
        folder,
        'agent_resolve && agent_review repo prompt.md >/dev/null && echo "$AGENT_BIN" && echo "$PATH"',
        PATH=path,
        STUB_SIGNED_IN="claude",
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [str(folder / "claude"), path]


# A codex with two enabled MCP servers: `mcp list` drops those a -c override disabled, unless STUB_MCP_LIST replaces
# its answer. Every exec call is logged.
MCP_CODEX = """#!/usr/bin/env bash
case "$1 $2" in "login status") exit 0 ;; esac
[[ $1 == sandbox ]] && exit 0
if [[ "$*" == *"mcp list --json" ]]; then
    [[ -n ${STUB_MCP_LIST+set} ]] && echo "$STUB_MCP_LIST" && exit 0
    jq -nc --arg args "$*" '[("node_repl", "home-assistant") as $name
        | {name: $name, enabled: ($args | contains("mcp_servers." + $name + ".enabled=false") | not)}]'
    exit 0
fi
echo "$*" >>"$HOME/codex.calls"
for arg in "$@"; do
    case "$prev" in --output-last-message) echo "codex answer" >"$arg" ;; esac
    prev="$arg"
done
"""


def _mcp_codex(tmp_path: Path, script: str, **env: str) -> subprocess.CompletedProcess[str]:
    folder = _bin(tmp_path)
    (folder / "codex").write_text(MCP_CODEX, encoding="utf-8")
    (folder / "codex").chmod(0o755)
    (tmp_path / "export").mkdir()
    return _run(tmp_path, folder, f"agent_resolve && {script}", AGENT_CLI="codex", **env)


@pytest.mark.parametrize("script", ["agent_review export prompt.md", "agent_prompt prompt.md"])
@pytest.mark.unit
def test_codex_runs_with_every_mcp_server_off(tmp_path: Path, script: str) -> None:
    """MCP tools run outside Codex's sandbox, so every configured server, app and plugin is switched off."""
    result = _mcp_codex(tmp_path, script)

    assert result.returncode == 0, result.stderr
    call = (tmp_path / "codex.calls").read_text(encoding="utf-8")
    assert "--disable apps --disable plugins" in call
    assert "-c mcp_servers.node_repl.enabled=false" in call
    assert "-c mcp_servers.home-assistant.enabled=false" in call


@pytest.mark.parametrize(
    "listing",
    [
        pytest.param("", id="no-answer"),
        pytest.param("not json", id="unreadable"),
        pytest.param('{"name": "x"}', id="not-a-list"),
        pytest.param('[{"name": "a.b", "enabled": true}]', id="name-an-override-cannot-address"),
        pytest.param('[{"name": "stuck", "enabled": true}]', id="stays-enabled"),
    ],
)
@pytest.mark.unit
def test_codex_sends_nothing_when_an_mcp_server_may_stay_on(tmp_path: Path, listing: str) -> None:
    """Without proof that no server is left, the review does not start."""
    result = _mcp_codex(tmp_path, "agent_review export prompt.md", STUB_MCP_LIST=listing)

    assert result.returncode == 1
    assert "Could not switch off" in result.stderr
    assert not (tmp_path / "codex.calls").exists()
