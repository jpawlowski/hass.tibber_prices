#!/usr/bin/env bash
# Finds the project's own copy of a tool for the commands in .pre-commit-config.yaml.
# A git hook inherits no `mise env`, so what comes first on PATH can be another release, or a mise shim that has no
# version in this checkout and only fails. Works from the repository root and, unlike output.sh, in macOS's bash 3.2.

# Print the path of mise, which script/setup/toolchain installs where not every PATH looks.
_find_mise() {
    command -v mise 2>/dev/null && return 0
    [[ -x $HOME/.local/bin/mise ]] && printf '%s\n' "$HOME/.local/bin/mise"
}

# Print the path of tool $1: the version mise resolves here, else the first copy on PATH that is no mise shim. Not
# through `mise exec`, which first installs every other tool mise.toml names and this machine lacks.
_find_tool() {
    local candidate mise
    if mise="$(_find_mise)" && "$mise" which "$1" 2>/dev/null; then
        return 0
    fi
    # A mise shim is a link to mise itself; the shims of pyenv or asdf are the tool.
    while IFS= read -r candidate; do
        if [[ -n $candidate && $(readlink "$candidate") != */mise ]]; then
            printf '%s\n' "$candidate"
            return 0
        fi
    done <<<"$(type -aP "$1")"
    return 1
}

# run_venv_tool TOOL ARGS... — a tool bootstrap installs into the venv. Without one anywhere the commit goes through.
run_venv_tool() {
    local tool=$1 found=".local/ha-venv/bin/$1"
    shift
    if [[ -x $found ]] || found="$(_find_tool "$tool")"; then
        "$found" "$@"
    else
        echo "⚠️  Skipping $tool (venv not ready)"
    fi
}

# run_mise_tool TOOL ARGS... — a tool mise.toml pins. When it is nowhere yet, mise exec installs it or says why not.
run_mise_tool() {
    local tool=$1 found mise
    shift
    if found="$(_find_tool "$tool")"; then
        "$found" "$@"
    elif mise="$(_find_mise)"; then
        "$mise" exec -- "$tool" "$@"
    else
        echo "⚠️  Skipping $tool (toolchain not ready)"
    fi
}
