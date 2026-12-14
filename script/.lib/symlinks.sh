#!/usr/bin/env bash

# script/.lib/symlinks.sh: Report a checkout that holds plain files where the repository has symlinks
#
# Git without symlink support writes each link's target into a text file and git status stays clean, so nothing else
# notices. The links are read from the index, which covers one a project adds itself. Only a file that holds nothing
# but its target is reported: the repair deletes it, and one replaced on purpose must survive that.
#
# Usage:
#   source script/.lib/symlinks.sh
#   report_missing_symlinks   # from the repository root; prints nothing when every link is one, always returns 0

report_missing_symlinks() {
    local blob link placeholders=()
    while read -r _ blob _ link; do
        if [[ -f $link && ! -L $link && $(git hash-object --no-filters "$link") == "$blob" ]]; then
            placeholders+=("$(printf '%q' "$link")")
        fi
    done < <(git -c core.quotePath=false ls-files -s 2>/dev/null | awk '/^120000 /')
    if ((${#placeholders[@]})); then
        echo "This checkout has no symlinks: ${placeholders[*]} should be links and are plain files, so skills," \
            "path-scoped rules and whatever else reads them are missing. Agents: tell the developer. Repair (on Windows, turn on Developer Mode first): git config core.symlinks true &&" \
            "rm ${placeholders[*]} && git --literal-pathspecs checkout -- ${placeholders[*]}"
    fi
}
