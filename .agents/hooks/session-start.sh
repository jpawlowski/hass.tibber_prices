#!/usr/bin/env bash

# .agents/hooks/session-start.sh: Prepare the toolchain and the development environment for an agent session
#
# Reads a SessionStart payload on stdin and works in the checkout its `cwd` names, which is the worktree rather than
# the main checkout when the two differ. Run by hand from a terminal, it works in the current directory and says
# what it found. Where the agent provides CLAUDE_ENV_FILE, every later command of the session applies `mise env`, so
# it gets the pinned tools and the Home Assistant venv. Then it reports or starts what is missing — everything slow
# runs in the background with its state in .local/<script>.status and its output in .local/<script>.log, except the
# cloud session's plugin install, which has to finish before the session reads its skills:
#
#   - In a cloud session (CLAUDE_CODE_REMOTE=true), which starts on a fresh machine every time, it first installs the
#     agent plugins, in the foreground because a plugin installed later reaches no session on that machine, then runs
#     script/setup/bootstrap — mise, the pinned tools, Home Assistant and the test dependencies.
#   - Anywhere else — the dev container included, where VS Code runs it for every new agent session — a checkout
#     without a venv that no bootstrap is running or has failed in, such as each new worktree an agent opens, runs
#     script/setup/bootstrap for this checkout alone, never the main checkout of a worktree. Otherwise it runs
#     script/setup/toolchain, which installs mise only where the environment belongs to the project. When the agent
#     plugins this checkout installed fell behind the pin, it brings them up to date in the background, and it says
#     when the haci rules files are older than the release the pinned major tag points at.
#   - Wherever the venv exists, a missing .venv link is restored, and missing npm packages are installed by
#     script/setup/node-packages, unless a bootstrap that brings both is running or has failed.
#
# Started by a bash older than 4.4, such as a Mac's /bin/bash, it runs itself again under a Homebrew bash and puts a
# link to that one, and nothing else of its directory, first on PATH for the session and for what it starts. mise is
# kept from reading configs above the checkout, such as the main checkout's around a nested worktree.
#
# A checkout without symlinks is reported with its repair, and native Windows as unsupported, where nothing is set up.
#
# A run already in progress, such as the dev container's own setup, is waited for rather than started again. Plain
# stdout becomes context for the agent; everything else goes to stderr. Never fails a session: exits 0.
#
# Usage:
#   .agents/hooks/session-start.sh < payload.json
#   .agents/hooks/session-start.sh               # by hand, in the current checkout

set -euo pipefail

bash_is_current() {
    ((BASH_VERSINFO[0] > 4 || (BASH_VERSINFO[0] == 4 && BASH_VERSINFO[1] >= 4)))
}

# The agents start this hook as `bash <file>`, which on a Mac is bash 3.2. Re-exec before stdin is read, so the
# payload passes through untouched; only an answer of "current" counts, so a candidate that cannot run is skipped too.
bash_candidates=(/opt/homebrew/bin/bash /usr/local/bin/bash)

if ! bash_is_current && [[ -z ${SESSION_START_BASH:-} ]]; then
    for candidate in "${bash_candidates[@]}"; do
        [[ -x $candidate ]] || continue
        "$candidate" -c "$(declare -f bash_is_current); bash_is_current" 2>/dev/null || continue
        # shellcheck disable=SC2093 # replacing this shell is the point; nothing after it should run
        SESSION_START_BASH="$candidate" exec "$candidate" "$0" "$@"
    done
fi

manual=0
dir=""
if [[ -t 0 ]]; then
    manual=1
    dir="$PWD"
else
    input="$(cat || true)"
    re='"cwd"[[:space:]]*:[[:space:]]*"([^"]*)"'
    if [[ $input =~ $re ]]; then
        dir="${BASH_REMATCH[1]}"
    fi
fi

note() {
    if [[ $manual -eq 1 ]]; then
        echo "session-start.sh: $1" >&2
    fi
}

if [[ -z $dir ]] || ! cd "$dir" 2>/dev/null; then
    echo "session-start.sh: no usable cwd in the hook input; run script/setup/bootstrap yourself" >&2
    exit 0
fi
if ! top="$(git rev-parse --show-toplevel 2>/dev/null)"; then
    note "$dir is not inside a git checkout; nothing to do"
    exit 0
fi
cd "$top"
if [[ ! -x script/setup/bootstrap ]]; then
    note "$top has no script/setup/bootstrap; nothing to do"
    exit 0
fi

# Without its links the agent silently has neither the skills nor the path-scoped rules.
# shellcheck source=script/.lib/symlinks.sh
source script/.lib/symlinks.sh
report_missing_symlinks

case "$(uname -s)" in
MINGW* | MSYS* | CYGWIN*)
    echo "This session runs natively on Windows, which this repository does not support: the scripts under" \
        "script/ and Home Assistant need Linux or macOS. Tell the developer to open the repository in WSL2 or" \
        "the dev container (docs/development/LOCAL_SETUP.md). Nothing was set up."
    exit 0
    ;;
esac

if ! bash_is_current; then
    echo "The scripts under script/ need bash 4.4 or newer, the bash running this hook is $BASH_VERSION, and" \
        "none of ${bash_candidates[*]} holds a newer one; on macOS, brew install bash."
    exit 0
fi

# A worktree nested under another checkout makes mise read both. Exported before output.sh is sourced, because that
# applies `mise env` and marks the environment applied, which every background run below inherits instead of asking.
ceiling="$(dirname "$top")"
export MISE_CEILING_PATHS="$ceiling${MISE_CEILING_PATHS:+:$MISE_CEILING_PATHS}"

# The scripts started below resolve `#!/usr/bin/env bash` through PATH, where the 3.2 this hook left behind still comes
# first. A link to the bash it re-executed under, and to nothing else of that directory, puts it ahead of them.
if [[ -n ${SESSION_START_BASH:-} ]]; then
    # Renamed in from a name of this process: `ln -sfn` unlinks first, and another session's script here may be
    # resolving bash through this directory just then. Both write the same target, so losing the race costs nothing.
    if mkdir -p .local/hook-bash &&
        ln -sfn "$SESSION_START_BASH" ".local/hook-bash/bash.$$" &&
        mv -f ".local/hook-bash/bash.$$" .local/hook-bash/bash; then
        export PATH="$top/.local/hook-bash:$PATH"
    else
        rm -f ".local/hook-bash/bash.$$"
    fi
fi

# shellcheck source=script/.lib/output.sh
source script/.lib/output.sh

if [[ -n ${CLAUDE_ENV_FILE:-} ]]; then
    {
        # Assigned rather than appended: the agent reads this file before every command of the session.
        printf 'export MISE_CEILING_PATHS=%q\n' "$ceiling"
        # shellcheck disable=SC2016 # $PATH expands when the agent reads the file, not now
        if [[ -n ${SESSION_START_BASH:-} ]]; then
            printf 'PATH=%q:"$PATH"\n' "$top/.local/hook-bash"
        fi
        # shellcheck disable=SC2016 # expands when the agent reads the file, before each command
        echo 'PATH="$HOME/.local/bin:$PATH"; eval "$(MISE_HIDE_UPDATE_WARNING=1 mise env -s bash 2>/dev/null)"'
    } >>"$CLAUDE_ENV_FILE"
fi

in_background() {
    local launcher=(nohup)
    if command -v setsid >/dev/null 2>&1; then
        launcher=(setsid nohup)
    fi
    mkdir -p .local
    "${launcher[@]}" "script/setup/$1" "${@:2}" >".local/$1.log" 2>&1 </dev/null &
}

bootstrap_started() {
    echo "$* .local/bootstrap.status reads running, done or failed, and .local/bootstrap.log has the progress. Wait" \
        "for done before running script/test, script/lint, script/type-check or script/develop."
}

bootstrap_failed() {
    echo "$* of script/setup/bootstrap failed; .local/bootstrap.log says why. Fix it and run script/setup/bootstrap" \
        "again before running script/test, script/lint, script/type-check or script/develop."
}

bootstrap="$(run_state bootstrap)"
have_venv=0
if resolve_venv_path >/dev/null 2>&1; then
    have_venv=1
fi

# The two can go missing while the venv survives, and only a bootstrap would bring them back.
if [[ ! -e .venv && -f .local/ha-venv/bin/activate ]]; then
    link_workspace_venv
    use_mise_env
    note "restored the .venv link"
fi

restore_node_packages() {
    [[ -x script/setup/node-packages ]] && node_packages_missing || return 0
    local needed="committing, pushing, script/lint or script/type-check"
    local wait_for=".local/node-packages.status reads running, done or failed. Wait for done before $needed."
    case "$(run_state node-packages)" in
    running)
        echo "The npm packages are already being installed. $wait_for"
        ;;
    failed)
        echo "The npm packages are missing and the last run of script/setup/node-packages failed;" \
            ".local/node-packages.log says why. Fix it and run the script again before $needed."
        ;;
    *)
        if command -v npm >/dev/null 2>&1; then
            in_background node-packages --if-missing
            echo "The npm packages were missing and are being installed in the background. $wait_for"
        else
            echo "The npm packages are missing and npm is not installed. Ask the developer to install Node.js, then" \
                "run script/setup/node-packages before $needed."
        fi
        ;;
    esac
}

if [[ ${CLAUDE_CODE_REMOTE:-} == "true" ]]; then
    if [[ $bootstrap == "running" ]]; then
        note "the cloud setup is already running"
        exit 0
    fi
    # Once per boot: a later start on this machine (resume, compaction) finds this boot's run done, while the run a
    # snapshot carried predates the boot.
    if [[ $bootstrap == "done" && $have_venv -eq 1 ]] && ! _written_before_boot .local/bootstrap.status; then
        restore_node_packages
        note "cloud session already set up; nothing to start"
        exit 0
    fi
    # Every session, also one whose snapshot holds a finished environment from before the last pull: the install is
    # quick when nothing changed, and below the hook's own 180-second limit, so the rest still runs when it hangs.
    mkdir -p .local
    if timeout 120 script/setup/agent-plugins --strict >.local/agent-plugins.log 2>&1; then
        note "agent plugins installed before the session's skills are read"
    else
        echo "Installing the agent plugins failed (.local/agent-plugins.log). A haci-* skill the routing table in" \
            "AGENTS.md names may be missing from your skill list; read its SKILL.md under" \
            "$HOME/.claude/plugins/marketplaces/*/plugins/*/skills/ instead."
    fi
    # A failure the snapshot carried is retried: the setup script reports it and leaves the rest to the sessions.
    if [[ $bootstrap == "failed" ]] && ! _written_before_boot .local/bootstrap.status; then
        bootstrap_failed "The background run"
        exit 0
    fi
    # The plugins are in already, so bootstrap only checks them.
    (
        export INSTALL_AGENT_PLUGINS=0
        in_background bootstrap
    )
    if [[ $have_venv -eq 1 ]]; then
        bootstrap_started "The development environment from this cloud environment's snapshot is being brought up to" \
            "date in the background."
    else
        bootstrap_started "The development environment is being set up in the background (mise, the pinned tools," \
            "Home Assistant and its test dependencies; several minutes)."
    fi
    exit 0
fi

# Bootstrap runs the toolchain and installs the agent plugins itself. A failed run is reported below, not retried.
# Without mise or uv it can only fail, since the toolchain installs mise here only when asked to.
if [[ $have_venv -eq 0 && $bootstrap != "running" && $bootstrap != "failed" ]]; then
    if ! command -v mise >/dev/null 2>&1 && ! command -v uv >/dev/null 2>&1 && [[ ! -x $HOME/.local/bin/mise ]]; then
        echo "This checkout has no development environment yet, and neither mise nor uv is installed. Ask the" \
            "developer to install mise (https://mise.jdx.dev/getting-started.html), then run script/setup/bootstrap" \
            "(several minutes) before script/test, script/lint, script/type-check or script/develop."
        exit 0
    fi
    in_background bootstrap
    tell=""
    if [[ $manual -eq 0 ]]; then
        tell="Tell the developer that this setup runs."
    fi
    bootstrap_started "This checkout has no development environment yet, so it is being set up in the background" \
        "(mise's pinned tools, Home Assistant and its test dependencies; several minutes).${tell:+ $tell}"
    exit 0
fi

toolchain="$(run_state toolchain)"
if [[ $toolchain == "failed" ]]; then
    echo "The last run of script/setup/toolchain failed; .local/toolchain.log says why."
fi
if [[ $bootstrap != "running" && $toolchain != "running" && -x script/setup/toolchain ]]; then
    in_background toolchain
    note "checking the pinned tools in the background (.local/toolchain.log)"
fi

if [[ $bootstrap != "running" && $bootstrap != "failed" ]]; then
    restore_node_packages
fi

if [[ $bootstrap != "running" && "$(run_state agent-plugins)" != "running" && -x script/setup/agent-plugins ]] &&
    python3 script/.lib/agent_plugins.py --moved >/dev/null 2>&1; then
    in_background agent-plugins
    echo "The agent plugins this checkout installed are at another release than .claude/settings.json pins;" \
        "script/setup/agent-plugins is updating them in the background (.local/agent-plugins.log). Skills of the" \
        "pinned release load from the next session on."
fi
if [[ -x script/haci-vendor ]] && rules="$(python3 script/.lib/haci_vendor.py --behind 2>/dev/null)"; then
    echo "The ${rules#the }. The haci Rules Update workflow opens a pull request for them each week;" \
        "script/haci-vendor copies them now, when a task depends on the newer rules."
fi

if [[ $have_venv -eq 0 && $bootstrap == "running" ]]; then
    echo "script/setup/bootstrap is already running (in the dev container: its own setup after creation). Wait" \
        "for .local/bootstrap.status to read done instead of starting it again before running script/test," \
        "script/lint, script/type-check or script/develop."
elif [[ $bootstrap == "failed" ]]; then
    bootstrap_failed "The last run"
else
    note "the development environment is ready; nothing to report"
fi
exit 0
