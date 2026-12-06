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
#   - Anywhere else — the dev container included, where VS Code runs it for every new agent session — it runs
#     script/setup/toolchain, which installs mise only where the environment belongs to the project, and tells the
#     agent when the checkout still needs script/setup/bootstrap, without running that unasked. When the agent
#     plugins this checkout installed fell behind the pin, it brings them up to date in the background, and it says
#     when the haci rules files are older than the release the pinned major tag points at.
#
# A run already in progress, such as the dev container's own setup, is waited for rather than started again. Plain
# stdout becomes context for the agent; everything else goes to stderr. Never fails a session: exits 0.
#
# Usage:
#   .agents/hooks/session-start.sh < payload.json
#   .agents/hooks/session-start.sh               # by hand, in the current checkout

set -euo pipefail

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

if ((BASH_VERSINFO[0] < 4 || (BASH_VERSINFO[0] == 4 && BASH_VERSINFO[1] < 4))); then
    echo "The scripts under script/ need bash 4.4 or newer, and the bash on PATH is $BASH_VERSION;" \
        "on macOS, brew install bash and put /opt/homebrew/bin before /bin in PATH."
    exit 0
fi

# shellcheck source=script/.lib/output.sh
source script/.lib/output.sh

if [[ -n ${CLAUDE_ENV_FILE:-} ]]; then
    # shellcheck disable=SC2016 # expands when the agent reads the file, before each command
    echo 'PATH="$HOME/.local/bin:$PATH"; eval "$(MISE_HIDE_UPDATE_WARNING=1 mise env -s bash 2>/dev/null)"' \
        >>"$CLAUDE_ENV_FILE"
fi

in_background() {
    local launcher=(nohup)
    if command -v setsid >/dev/null 2>&1; then
        launcher=(setsid nohup)
    fi
    mkdir -p .local
    "${launcher[@]}" "script/setup/$1" >".local/$1.log" 2>&1 </dev/null &
}

bootstrap="$(run_state bootstrap)"
have_venv=0
if resolve_venv_path >/dev/null 2>&1; then
    have_venv=1
fi

if [[ ${CLAUDE_CODE_REMOTE:-} == "true" ]]; then
    if [[ $bootstrap == "running" ]]; then
        note "the cloud setup is already running"
        exit 0
    fi
    # Once per boot: a later start on this machine (resume, compaction) finds this boot's run done, while the run a
    # snapshot carried predates the boot.
    if [[ $bootstrap == "done" && $have_venv -eq 1 ]] && ! _written_before_boot .local/bootstrap.status; then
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
        echo "The background run of script/setup/bootstrap failed; .local/bootstrap.log says why. Fix it and run" \
            "script/setup/bootstrap again before script/test, script/lint, script/type-check or script/develop."
        exit 0
    fi
    # The plugins are in already, so bootstrap only checks them.
    (
        export INSTALL_AGENT_PLUGINS=0
        in_background bootstrap
    )
    if [[ $have_venv -eq 1 ]]; then
        echo "The development environment from this cloud environment's snapshot is being brought up to date in the" \
            "background; .local/bootstrap.status reads running, done or failed. Wait for done before running" \
            "script/test, script/lint, script/type-check or script/develop."
    else
        echo "The development environment is being set up in the background (mise, the pinned tools, Home Assistant" \
            "and its test dependencies; several minutes). .local/bootstrap.status reads running, done or failed," \
            "and .local/bootstrap.log has the progress. Wait for done before running script/test, script/lint," \
            "script/type-check or script/develop."
    fi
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

if [[ $have_venv -eq 0 ]]; then
    if [[ $bootstrap == "running" ]]; then
        echo "script/setup/bootstrap is already running (in the dev container: its own setup after creation). Wait" \
            "for .local/bootstrap.status to read done instead of starting it again before running script/test," \
            "script/lint, script/type-check or script/develop."
    else
        echo "This checkout has no development environment yet. Run script/setup/bootstrap (several minutes) before" \
            "script/test, script/lint, script/type-check or script/develop."
    fi
elif [[ $bootstrap == "failed" ]]; then
    echo "The last run of script/setup/bootstrap failed; .local/bootstrap.log says why."
else
    note "the development environment is ready; nothing to report"
fi
exit 0
