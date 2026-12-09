#!/usr/bin/env bash
# Coding agent CLI library
# shellcheck disable=SC2034  # AGENT_NAME and AGENT_BIN are used by sourcing scripts
#
# Runs a one-shot prompt through whichever coding agent CLI is installed and signed in — Claude Code, Codex, GitHub
# Copilot or OpenCode, all four of which the dev container installs. agent_prompt expects no tool use, so everything
# the agent needs is in the prompt; agent_review starts it in a directory to read. How far each CLI is held to that
# differs: see _agent_run.
#
# Variables read:
#   AGENT_CLI    claude, codex, copilot or opencode; unset or "auto" picks one (see agent_resolve)
#   AGENT_MODEL  model passed to the CLI; unset leaves the CLI's own default (for copilot: COPILOT_MODEL)
#
# Set after agent_resolve:
#   AGENT_NAME   the chosen CLI's name
#   AGENT_BIN    the absolute path that runs it

AGENT_CLIS=(claude codex copilot opencode)

# _agent_path: print PATH with its absolute entries only. A relative or empty one is looked up from the current
# directory, which for a review holds the code under review. Never prints an empty PATH, which means that directory.
_agent_path() {
    local entry entries=() kept=""
    IFS=: read -r -a entries <<<"$PATH"
    for entry in ${entries[@]+"${entries[@]}"}; do
        if [[ "$entry" == /* ]]; then
            kept="${kept:+$kept:}$entry"
        fi
    done
    echo "${kept:-/usr/bin:/bin}"
}

# _agent_bin NAME: print the absolute path of one CLI, or nothing when it is not installed.
_agent_bin() {
    # The developer's own install in the caller's checkout, never in the export under review.
    if [[ "$1" == copilot && -x "$PWD/node_modules/.bin/copilot" ]]; then
        echo "$PWD/node_modules/.bin/copilot"
    else
        PATH="$(_agent_path)" type -P "$1" || true
    fi
}

# _agent_login NAME: print how to sign in to one CLI.
_agent_login() {
    case "$1" in
    claude) echo "run claude and type /login" ;;
    codex) echo "codex login" ;;
    copilot) echo "copilot login" ;;
    opencode) echo "opencode auth login" ;;
    esac
}

# _agent_has_key NAME: succeed when the environment holds a key the CLI signs in with — no process needed.
_agent_has_key() {
    case "$1" in
    claude) [[ -n "${ANTHROPIC_API_KEY:-}" ]] ;;
    codex) [[ -n "${CODEX_API_KEY:-}${OPENAI_API_KEY:-}" ]] ;;
    # GH_TOKEN and GITHUB_TOKEN are often set for gh or CI without Copilot access, so they prove nothing.
    copilot) [[ -n "${COPILOT_GITHUB_TOKEN:-}" ]] ;;
    *) return 1 ;;
    esac
}

# _agent_bounded SECONDS COMMAND...: run COMMAND, killed after SECONDS; macOS has no timeout(1), so perl's alarm there.
_agent_bounded() {
    if command -v timeout >/dev/null 2>&1; then
        timeout "$@"
    else
        perl -e 'alarm shift; exec @ARGV or exit 127' "$@"
    fi
}

# _agent_signed_in NAME BIN: 0 when signed in, 1 when not, 2 when the CLI cannot tell without sending a request.
# Every check is local and bounded, so a CLI that waits for input cannot hang the caller.
_agent_signed_in() {
    local out
    _agent_has_key "$1" && return 0
    case "$1" in
    claude)
        _agent_bounded 10 "$2" auth status --json </dev/null 2>/dev/null | jq -e '.loggedIn == true' >/dev/null 2>&1
        ;;
    codex)
        _agent_bounded 10 "$2" login status </dev/null >/dev/null 2>&1
        ;;
    opencode)
        out="$(_agent_bounded 10 "$2" auth list </dev/null 2>/dev/null)" || return 1
        [[ -n "$out" && "$out" != *"No authenticated"* ]]
        ;;
    copilot)
        return 2
        ;;
    esac
}

# _agent_session_cli: print the CLI of the agent session this runs in, as ha_actor in output.sh recognises it.
_agent_session_cli() {
    local agent="${AI_AGENT:-}"
    agent="${agent%%_*}"
    agent="$(printf '%s' "$agent" | tr '[:upper:]' '[:lower:]')"
    if [[ " ${AGENT_CLIS[*]} " == *" $agent "* ]]; then
        echo "$agent"
    elif [[ -n "${CLAUDECODE:-}" ]]; then
        echo claude
    fi
}

# _agent_use NAME BIN: make NAME the chosen CLI.
_agent_use() {
    AGENT_NAME="$1"
    AGENT_BIN="$2"
    if [[ "$1" == copilot && -z "${AGENT_MODEL:-}" ]]; then
        AGENT_MODEL="${COPILOT_MODEL:-}"
    fi
}

# agent_resolve [--any] [--other]: set AGENT_NAME and AGENT_BIN, or fail saying what is missing.
#
# AGENT_CLI names one CLI, which must be installed and, unless --any, not known to be signed out. Otherwise, in order:
# the CLI of the agent session this runs in, then the first CLI with a key in the environment, then the first that
# reports being signed in, then one that cannot tell. --any takes the first installed CLI without asking: an
# interactive session lets the user sign in there. --other never takes the CLI of the session this runs in, for a
# second opinion from a different agent.
agent_resolve() {
    local any="" other="" session="" arg i name bin status unknown="" unknown_bin="" installed=() bins=()
    for arg in "$@"; do
        case "$arg" in
        --any) any=1 ;;
        --other) other=1 ;;
        esac
    done
    if [[ -n "$other" ]]; then
        session="$(_agent_session_cli)"
    fi

    if [[ -n "${AGENT_CLI:-}" && "$AGENT_CLI" != auto ]]; then
        if [[ " ${AGENT_CLIS[*]} " != *" $AGENT_CLI "* ]]; then
            echo "AGENT_CLI=$AGENT_CLI is not one of: ${AGENT_CLIS[*]}" >&2
            return 1
        fi
        if [[ -n "$session" && "$AGENT_CLI" == "$session" ]]; then
            echo "AGENT_CLI=$AGENT_CLI is the CLI this session runs in, which --other excludes" >&2
            return 1
        fi
        bin="$(_agent_bin "$AGENT_CLI")"
        if [[ -z "$bin" ]]; then
            echo "AGENT_CLI=$AGENT_CLI, but $AGENT_CLI is not installed (relative PATH entries do not count)" >&2
            return 1
        fi
        if [[ -z "$any" ]]; then
            status=0
            _agent_signed_in "$AGENT_CLI" "$bin" || status=$?
            if [[ $status -eq 1 ]]; then
                echo "AGENT_CLI=$AGENT_CLI, but it is not signed in — $(_agent_login "$AGENT_CLI")" >&2
                return 1
            fi
        fi
        _agent_use "$AGENT_CLI" "$bin"
        return 0
    fi

    if [[ -z "$other" ]]; then
        name="$(_agent_session_cli)"
        if [[ -n "$name" ]] && bin="$(_agent_bin "$name")" && [[ -n "$bin" ]]; then
            _agent_use "$name" "$bin"
            return 0
        fi
    fi

    for name in "${AGENT_CLIS[@]}"; do
        [[ "$name" == "$session" ]] && continue
        bin="$(_agent_bin "$name")"
        [[ -n "$bin" ]] || continue
        if [[ -n "$any" ]] || _agent_has_key "$name"; then
            _agent_use "$name" "$bin"
            return 0
        fi
        installed+=("$name")
        bins+=("$bin")
    done

    for ((i = 0; i < ${#installed[@]}; i++)); do
        status=0
        _agent_signed_in "${installed[$i]}" "${bins[$i]}" || status=$?
        if [[ $status -eq 0 ]]; then
            _agent_use "${installed[$i]}" "${bins[$i]}"
            return 0
        fi
        if [[ $status -eq 2 && -z "$unknown" ]]; then
            unknown="${installed[$i]}"
            unknown_bin="${bins[$i]}"
        fi
    done

    if [[ -n "$unknown" ]]; then
        _agent_use "$unknown" "$unknown_bin"
        return 0
    fi
    if [[ ${#installed[@]} -eq 0 ]]; then
        echo "No coding agent CLI${session:+ other than $session} found — install one of: ${AGENT_CLIS[*]}" >&2
        return 1
    fi
    echo "No agent CLI is signed in. Sign in to one of them:" >&2
    for name in "${installed[@]}"; do
        echo "  $name: $(_agent_login "$name")" >&2
    done
    return 1
}

# _agent_run MODE DIR FILE: send the prompt in FILE through the chosen CLI and print only the agent's answer.
#
# MODE "prompt" runs the CLI in an empty directory (Copilot, which would ask to trust it, with
# --no-custom-instructions instead), so it loads none of this repository's agent instructions or session hooks. MODE
# "review" runs it in DIR with its agent instructions, to read and not to write. The caller writes the diff into a
# file in DIR, and makes DIR no git checkout, so no session-start hook acts there.
#
# What holds the CLI back differs. Claude Code gets no built-in tools for a prompt, but keeps its MCP servers; for a
# review it gets reading tools only, and none of the project's settings or MCP servers, which would widen that. Codex gets no MCP server, app or plugin
# and a read-only sandbox for its shell, which stops writes there but not reads outside DIR; its web search stays on,
# to check against current documentation. Copilot is denied writing and the shell, since git and rg take options that
# write files or run commands, and OpenCode runs its plan agent; both keep their other tools and MCP servers.
#
# The directory each mode cds into also goes on MISE_IGNORED_CONFIG_PATHS, since a CLI installed as a mise shim loads
# its working directory's configs first.
# The CLI inherits PATH from _agent_path, so its own lookups (`#!/usr/bin/env node`) find nothing there either.
#
# The answer is collected before any of it is printed, and an answer with nothing but whitespace in it fails instead:
# a CLI that starts and says nothing leaves a report that reads exactly like a review that found nothing.
_AGENT_CODEX_NO_SANDBOX='bwrap: .*(namespace|Operation not permitted)'
_agent_codex_no_sandbox() {
    echo "Codex cannot start its read-only sandbox here (bubblewrap needs unprivileged user namespaces), so it could review nothing — pick another AGENT_CLI" >&2
}

# _agent_codex_mcp_enabled DIR ARGS...: print the names of the MCP servers Codex would start in DIR with ARGS.
_agent_codex_mcp_enabled() {
    local dir="$1" list
    shift
    list="$(cd "$dir" && _agent_bounded 30 "$AGENT_BIN" "$@" mcp list --json </dev/null)" || return 1
    [[ -n "$list" ]] || return 1
    jq -r 'if type == "array" then .[] | select(.enabled != false) | .name else error("not a list") end' <<<"$list"
}

# _agent_codex_no_mcp DIR: set the caller's codex_off to the options that leave Codex no MCP server, or fail.
# MCP servers run outside Codex's sandbox, and `exec` calls a tool that declares itself read-only without asking, so
# `--sandbox read-only` does not hold them.
_agent_codex_no_mcp() {
    local names name
    codex_off=(--disable apps --disable plugins)
    names="$(_agent_codex_mcp_enabled "$1" "${codex_off[@]}")" || return 1
    while read -r name; do
        [[ -n "$name" ]] || continue
        # Anything else would change what the dotted -c path below addresses.
        [[ "$name" =~ ^[A-Za-z0-9_-]+$ ]] || return 1
        codex_off+=(-c "mcp_servers.$name.enabled=false")
    done <<<"$names"
    ((${#codex_off[@]} > 4)) || return 0
    names="$(_agent_codex_mcp_enabled "$1" "${codex_off[@]}")" || return 1
    [[ -z "$names" ]]
}

_agent_run() {
    local mode="$1" dir="$2" prompt_file work answer path status=0 codex_off=()
    path="$(_agent_path)"
    local -x PATH="$path"
    prompt_file="$(cd "$(dirname "$3")" && pwd)/$(basename "$3")"
    work="$(mktemp -d)"
    answer="$work/answer.md"
    [[ "$mode" == prompt ]] && dir="$work"
    dir="$(cd "$dir" && pwd)"
    # A shim is a symlink to the mise binary, so it refuses a config at a path mise has never seen even with no mise
    # on PATH. Ignoring rather than trusting also leaves an `[env] _.source` of the code under review unrun.
    local -x MISE_IGNORED_CONFIG_PATHS="${MISE_IGNORED_CONFIG_PATHS:+$MISE_IGNORED_CONFIG_PATHS:}$dir"
    # No ignore list covers the dotenv file mise's env_file setting loads, so a review switches the setting off.
    [[ "$mode" == review ]] && local -x MISE_ENV_FILE=""
    set --
    if [[ -n "${AGENT_MODEL:-}" ]]; then
        set -- --model "$AGENT_MODEL"
    fi
    # A review's export is never a trusted project, so Codex ignores the limit in its .codex/config.toml.
    if [[ "$AGENT_NAME" == codex && "$mode" == review ]]; then
        set -- -c project_doc_max_bytes=65536 "$@"
    fi
    case "$AGENT_NAME" in
    claude)
        if [[ "$mode" == review ]]; then
            set -- --restricted --strict-mcp-config --setting-sources user --permission-mode dontAsk \
                --tools "Read,Grep,Glob" "$@" --allowedTools Read Grep Glob
        else
            set -- --tools "" "$@"
        fi
        (cd "$dir" && "$AGENT_BIN" --print "$@") <"$prompt_file" >"$answer" || status=$?
        ;;
    codex)
        if [[ $mode == review ]] && grep -qE "$_AGENT_CODEX_NO_SANDBOX" <<<"$("$AGENT_BIN" sandbox -- true 2>&1)"; then
            _agent_codex_no_sandbox
            rm -rf "$work"
            return 1
        fi
        if ! _agent_codex_no_mcp "$dir"; then
            echo "Could not switch off Codex's MCP servers (see \`codex mcp list\`), so nothing was sent — pick another AGENT_CLI" >&2
            rm -rf "$work"
            return 1
        fi
        (cd "$dir" && "$AGENT_BIN" exec --sandbox read-only --skip-git-repo-check "${codex_off[@]}" "$@" \
            --output-last-message "$answer" -) <"$prompt_file" >/dev/null 2>"$work/log" || status=$?
        cat "$work/log" >&2
        # Codex's Linux sandbox needs unprivileged user namespaces; without them every file read fails, and the
        # answer is a refusal that would otherwise pass for a finished review.
        if [[ $status -eq 0 && $mode == review ]] && grep -qE "$_AGENT_CODEX_NO_SANDBOX" "$work/log"; then
            _agent_codex_no_sandbox
            status=1
        fi
        ;;
    copilot)
        if [[ "$mode" == review ]]; then
            (cd "$dir" && "$AGENT_BIN" --silent --trust-folder --deny-tool='write' --deny-tool='shell' "$@") \
                <"$prompt_file" >"$answer" || status=$?
        else
            "$AGENT_BIN" --silent --no-custom-instructions --deny-tool='write' --deny-tool='shell' "$@" \
                <"$prompt_file" >"$answer" || status=$?
        fi
        ;;
    opencode)
        (cd "$dir" && "$AGENT_BIN" run --agent plan --archived "$@" --file "$prompt_file" \
            "Follow the instructions in the attached file and reply with nothing else.") >"$answer" || status=$?
        ;;
    esac
    if [[ $status -eq 0 ]] && ! grep -q '[^[:space:]]' "$answer" 2>/dev/null; then
        echo "$AGENT_NAME started but answered nothing — its own messages above say why; there is no answer to use" >&2
        status=1
    fi
    if [[ $status -eq 0 ]]; then
        cat "$answer"
    fi
    rm -rf "$work"
    return "$status"
}

# agent_prompt FILE: send the prompt in FILE, which needs no tools, with none of this repository's instructions.
agent_prompt() {
    _agent_run prompt "" "$1"
}

# agent_review DIR FILE: run the prompt in FILE inside DIR, to read it, with DIR's agent instructions.
agent_review() {
    _agent_run review "$1" "$2"
}

# agent_session: replace the shell with an interactive session of the chosen CLI.
agent_session() {
    if [[ -n "${AGENT_MODEL:-}" ]]; then
        exec "$AGENT_BIN" --model "$AGENT_MODEL"
    fi
    exec "$AGENT_BIN"
}
