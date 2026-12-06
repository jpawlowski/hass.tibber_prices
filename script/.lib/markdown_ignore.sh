#!/usr/bin/env bash

# script/.lib/markdown_ignore.sh: The project's own Markdown ignores, for Prettier and markdownlint-cli2
#
# .prettierignore and .markdownlint-cli2.jsonc belong to the blueprint and are replaced by every template sync.
# A project lists the Markdown it keeps away from both tools in .markdownignore instead, which the sync leaves
# alone: gitignore syntax, read by Prettier as one more ignore file and turned into exclusion globs for markdownlint.
#
# Usage:
#   source script/.lib/markdown_ignore.sh
#   prettier "${MARKDOWN_PRETTIER_IGNORE[@]}" --write ...
#   markdownlint-cli2 ... "${MARKDOWN_LINT_IGNORE[@]}"

MARKDOWN_IGNORE_FILE=".markdownignore"

# Naming an ignore file replaces Prettier's default pair, so both are named again.
# shellcheck disable=SC2034 # Read by the scripts that source this file
MARKDOWN_PRETTIER_IGNORE=(--ignore-path .gitignore --ignore-path .prettierignore --ignore-path "$MARKDOWN_IGNORE_FILE")
MARKDOWN_LINT_IGNORE=()

if [[ -f $MARKDOWN_IGNORE_FILE ]]; then
    while IFS= read -r _mi_line || [[ -n $_mi_line ]]; do
        _mi_line="${_mi_line%"${_mi_line##*[![:space:]]}"}"
        [[ -z $_mi_line || $_mi_line == \#* ]] && continue
        if [[ $_mi_line == !* ]]; then
            echo "⚠️  $MARKDOWN_IGNORE_FILE: markdownlint cannot take a negation, skipping it there: $_mi_line" >&2
            continue
        fi
        # gitignore anchors a pattern by a slash at its start or in its middle, not by one at its end.
        _mi_anchored=false
        [[ $_mi_line == /* || ${_mi_line%/} == */* ]] && _mi_anchored=true
        _mi_line="${_mi_line#/}"
        [[ $_mi_line == */ ]] && _mi_line="${_mi_line}**"
        $_mi_anchored || _mi_line="**/$_mi_line"
        MARKDOWN_LINT_IGNORE+=("#$_mi_line")
    done <"$MARKDOWN_IGNORE_FILE"
    unset _mi_line _mi_anchored
fi
