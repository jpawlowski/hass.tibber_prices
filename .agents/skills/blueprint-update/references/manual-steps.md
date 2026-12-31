# Manual steps

What an integration repository has to do by hand because template sync cannot do it, newest first. Each step has an id
for the `skipped` list in `.agents/blueprint-update.json`, the date it entered the blueprint, and a check that passes
once it is done. Run the check from the repository root.

## `beta-versioning` — 2026-12-31

**Check:** `jq -e '.packages["."] | .versioning == "prerelease" and has("prerelease") and has("prerelease-type")' release-please-config.json >/dev/null`

release-please planned the wrong version after a beta: a `fix` after `1.2.0-beta.1` gave `1.2.1-beta.1`, a `feat`
`1.3.0-beta.1`. Its `prerelease` strategy counts the beta up instead, and one switch starts and ends a series.
`release-please-config.json` is not synced, and agents may not edit it — the developer adds this to the `"."` package:

```json
"versioning": "prerelease",
"prerelease": false,
"prerelease-type": "beta.1",
```

Set `prerelease` to `true` if a beta series is running. How the switch works: `blueprint-release`, _A beta_.

## `private-repository-fetch` — 2026-12-29

**Check:** `! grep -qsE 'git fetch .*origin "pull/' .github/workflows/lint.yml .github/workflows/pr-title.yml`

On a private repository two workflows could not fetch a pull request, because their checkout keeps no credentials:
`Lint` failed on every push to `main` before it checked anything, and `PR title` never checked the single commits for
a rebase merge. The fixed `lint.yml` and `pr-title.yml` reach a repository through the sync only with
`TEMPLATE_SYNC_TARGET_PAT`; without one, copy both from the blueprint.

## `native-windows-unsupported` — 2026-12-14

**Check:** `grep -qs 'No native Windows' AGENTS.md`

Every script under `script/` now stops on native Windows, and the session hook and bootstrap report a checkout that
holds plain files where the repository has symlinks. `AGENTS.md` and `docs/` are not synced:

1. In _Outside the dev container_ in `AGENTS.md`, add the blueprint's **No native Windows** line. Keep the file
   within 32 KiB (`agents-md-codex-limit`).
2. Where `docs/development/LOCAL_SETUP.md` exists, take over its _Windows_ section from the blueprint and drop the
   older sentence about WSL2 under _On your own machine_.

## `logic-and-sources-layout` — 2026-12-13

**Check:** `grep -qs '^- .logic/. ' AGENTS.md && grep -qs 'coordinator/sources/' AGENTS.md && script/architecture-check >/dev/null`

The package list gained `logic/`, for a data model and computation without Home Assistant, and `coordinator/sources/`,
for one adapter per source in an integration with several. Both are optional, and `api/` and `logic/` must now import
nothing from `homeassistant` or the rest of the integration, which `script/architecture-check` enforces. `AGENTS.md`
is not synced:

1. In _Integration Structure_, add the `logic/` line and the `coordinator/sources/` note from the blueprint's
   `AGENTS.md`, and to the unique-ID contract the sentence pointing to `blueprint.config_flow` for a source with no
   device and no account. Keep the file within 32 KiB (`agents-md-codex-limit`).
2. Run `script/architecture-check`. A client in `api/` that imports Home Assistant moves that code into the
   coordinator, and a constant it takes from `const.py` moves into `api/`; computation found in `coordinator/` or
   `utils/` that needs no Home Assistant can move to `logic/` now or later.

## `readme-marketplace-page` — 2026-12-13

**Check:** `awk 'NF { print; exit }' README.md | grep -q 'ha-marketplace:exclude-start'`

The Marketplace's repository page already shows the name, description and author and installs the integration itself,
so the README leaves those parts out there. `README.md` is never synced; copy the placement from the blueprint's
`README.template.md`:

1. Put the H1, a header logo and any intro paragraph that only repeats the repository description inside the first
   exclude block, so the README starts with `<!-- ha-marketplace:exclude-start -->`.
2. Mark the whole Quick Start section, or the install section under its own name, as one block, and the
   "Made with ❤️ by" line as another.
3. A prerequisite only Quick Start names, such as an access token or a specific device, goes into a visible section,
   for example the _During Setup_ table.

Keep the AI development note, affiliation notices and documentation links visible.

## `agents-md-codex-limit` — 2026-12-08

**Check:** `test "$(wc -c < AGENTS.md)" -le 32768`

Codex loads 32 KiB of project instructions and cuts off the rest, so everything after that point of `AGENTS.md` never
reaches it. Rules that must hold before any skill loads — committing, pushing, breaking changes, posting — usually sit
in that tail. `.codex/config.toml`, which template sync delivers, raises the limit to 64 KiB, but Codex reads it only
in a project it trusts. To make the file fit without it:

1. Compare `wc -c AGENTS.md` with 32768. Where it is longer, run `script/second-review` or ask an agent to review the
   file for text that duplicates a skill, an instructions file or `AI_POLICY.md`, and cut that.
2. Take the blueprint's `AGENTS.md` as the model: its routing table is two tables, its agent plugins list and the
   _Outside the dev container_ and _Home Assistant test instance_ sections are short, and long procedures live in the
   skills they point to. Keep every rule that must hold before a skill loads.

A repository that is content with the raised limit records the step as skipped.

## `pr-title-body-edit` — 2026-12-08

**Check:** `! grep -qs 'changes\.title' .github/workflows/pr-title.yml`

Editing a pull request's description cancelled a running `PR title` check and skipped the new one, which counts as
passed, so the title went unchecked. The fixed `pr-title.yml` reaches a repository through the sync only with
`TEMPLATE_SYNC_TARGET_PAT`; without one, copy it from the blueprint.

## `readme-action-examples` — 2026-12-08

**Check:** `! grep -qsE '^## Custom Services[[:space:]]*$|(^|[^a-z0-9_])service: [a-z0-9_]+\.(reload_data|example_action)([^a-z0-9_]|$)' README.md && { ! grep -qsE '[a-z0-9_]\.reload_data([^a-z0-9_]|$)' README.md || grep -qs '^reload_data:' custom_components/*/services.yaml; } && { ! grep -qsE '[a-z0-9_]\.example_action([^a-z0-9_]|$)' README.md || grep -qs '^example_action:' custom_components/*/services.yaml; }`

The README template showed action examples that do not work as written, and the Marketplace shows the README to users.
`README.md` is never synced, so only new repositories get the corrected text:

1. Compare the actions `README.md` names with `custom_components/<domain>/services.yaml`. Describe only actions that
   file defines, with their required fields; remove the others, `<domain>.example_action` and `<domain>.reload_data`
   included. Where the integration has no actions, remove the section.
2. In the YAML examples, write `action:` where they say `service:`, and call the section _Custom Actions_.

For an integration that still has the blueprint's `refresh_data`, copy its example, with `config_entry_id`, from the
blueprint's `README.template.md`.

## `codeql-port-probe-alert` — 2026-12-08

**Check:** `open="$(gh api --paginate 'repos/{owner}/{repo}/code-scanning/alerts?state=open&per_page=100' --jq '.[] | select(.rule.id == "py/bind-socket-all-network-interfaces" and .most_recent_instance.location.path == "script/.lib/dev_ports.py") | .number')" && test -z "$open"`

CodeQL reports `script/.lib/dev_ports.py` for binding all network interfaces. This is a false positive: the bind only
tests whether a port is taken, and no inline comment closes the alert. Ask the developer, then dismiss it as
"false positive" under Security > Code scanning. A repository without code scanning records the step as skipped.

## `sync-manual-steps-notice` — 2026-12-08

**Check:** `test -f .github/workflows/template-sync-manual-steps.yml`

A new workflow comments on each template sync pull request which of these steps are still open. It reaches a repository
through the sync only with `TEMPLATE_SYNC_TARGET_PAT`; without one, copy it from the blueprint. It follows the sync
workflow by name, and finds its pull request by the label `template-sync` and the branch prefix `chore/template_sync`,
so keep all three, or change them in both. `template-sync.yml` needs no change.

## `readme-seals` — 2026-12-08

**Check:** `grep -qs 'docs/blueprint/BUILT_ON.md' README.md`

The blueprint offers two optional seals, [explained on its own page](https://github.com/jpawlowski/ha-integration-blueprint/blob/main/docs/blueprint/BUILT_ON.md).
A new repository is asked by `initialize.sh`; an existing one is not, and the sync touches neither file. Ask the
developer, and say that the seals are self-declared, load from the blueprint's repository and appear under every
release's notes too. Add them only after a yes; otherwise record the step as skipped.

1. Put this block under the title of `README.md`. The sentence is the developer's to change or drop; the seals stay
   unchanged:

   <!-- prettier-ignore -->
   ```html
   <!-- blueprint-origin:start -->
   <!-- Optional: move or delete this block. If you keep the seals, leave them unchanged; the sentence is yours.
        The release notes get them from .github/release-notes/footer.md. -->
   <a href="https://github.com/jpawlowski/ha-integration-blueprint/blob/main/docs/blueprint/BUILT_ON.md#cared-for">
     <picture>
       <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/jpawlowski/ha-integration-blueprint/main/docs/blueprint/assets/cared-for-dark.svg">
       <img src="https://raw.githubusercontent.com/jpawlowski/ha-integration-blueprint/main/docs/blueprint/assets/cared-for-light.svg" alt="Cared for by a person" width="120" height="120" align="right">
     </picture>
   </a>
   <a href="https://github.com/jpawlowski/ha-integration-blueprint/blob/main/docs/blueprint/BUILT_ON.md#built-to-last">
     <picture>
       <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/jpawlowski/ha-integration-blueprint/main/docs/blueprint/assets/built-to-last-dark.svg">
       <img src="https://raw.githubusercontent.com/jpawlowski/ha-integration-blueprint/main/docs/blueprint/assets/built-to-last-light.svg" alt="Built to last, HA Blueprint" width="120" height="120" align="right">
     </picture>
   </a>

   AI tools help build this. Deciding what goes in and keeping it working still takes a person's time.
   <!-- blueprint-origin:end -->
   ```

2. Unless `.github/release-notes/footer.md` shows the seals already, append this to it, after a blank line where the
   file has text:

   <!-- prettier-ignore -->
   ```html
   <a href="https://github.com/jpawlowski/ha-integration-blueprint/blob/main/docs/blueprint/BUILT_ON.md#built-to-last">
     <picture>
       <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/jpawlowski/ha-integration-blueprint/main/docs/blueprint/assets/built-to-last-dark.svg">
       <img src="https://raw.githubusercontent.com/jpawlowski/ha-integration-blueprint/main/docs/blueprint/assets/built-to-last-light.svg" alt="Built to last, HA Blueprint" width="96" height="96">
     </picture>
   </a>
   <a href="https://github.com/jpawlowski/ha-integration-blueprint/blob/main/docs/blueprint/BUILT_ON.md#cared-for">
     <picture>
       <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/jpawlowski/ha-integration-blueprint/main/docs/blueprint/assets/cared-for-dark.svg">
       <img src="https://raw.githubusercontent.com/jpawlowski/ha-integration-blueprint/main/docs/blueprint/assets/cared-for-light.svg" alt="Cared for by a person" width="96" height="96">
     </picture>
   </a>
   ```

## `side-by-side-instances` — 2026-12-08

**Check:** `! grep -q 'debugpy\.\*5678' AGENTS.md && { ! grep -qs '^debugpy:' config/configuration.yaml || grep -qs 'HA_DEBUGPY_PORT' config/configuration.yaml; }`

`script/develop` now takes the next free port when 8123 or 5678 is taken, so several checkouts can run Home Assistant
at once, and stops only its own instance. The sync brings the scripts; `config/` and `AGENTS.md` are excluded from it:

1. Under `debugpy:` in `config/configuration.yaml`, add `port: !env_var HA_DEBUGPY_PORT 5678`. Without it debugpy
   stays on 5678.
2. In `AGENTS.md` › _Home Assistant test instance_, remove the force-restart line with `pkill`, which stops every
   checkout's instance: `script/develop` alone restarts. `script/blueprint-update` shows the blueprint's wording.

## `built-on-topic` — 2026-12-08

**Check:** `gh api "repos/{owner}/{repo}/topics" --jq '.names[]' | grep -qx built-on-ha-integration-blueprint`

Integrations built from the blueprint can list themselves under a shared GitHub topic, so people find them among the
many on GitHub. Ask the developer, and say that the topic is public, self-declared and no quality mark. Add it only
after a yes; this keeps the topics already there and changes no other setting:

```bash
gh repo edit --add-topic built-on-ha-integration-blueprint
```

On a no, or for a private repository, record the step as skipped.

## `marketplace-only` — 2026-12-07

**Check:** `! grep -qs '^HA_INSTALL_HACS=' .devcontainer/.env && ! grep -q '"hacs":' hacs.json && ! grep -qsE 'hacsbadge|hacs_repository|### Via HACS' README.md docs/user/GETTING_STARTED.md && ! grep -q 'publishing-through-hacs-here' AGENTS.md`

From Home Assistant 2026.11 the Marketplace is built in, so the blueprint no longer serves HACS before it. The sync
removes the HACS install from `script/setup/setup`; these files are yours. A repository that stays below 2026.11
(`HA_BLUEPRINT_FLOOR_ACCEPTED`) does step 3, records this step as skipped, and
installs HACS into its development instance from `script/hooks/setup/setup.post.sh` where it needs it.

1. Remove the `"hacs"` key from `hacs.json`, and `HA_INSTALL_HACS` from `.devcontainer/.env`.
2. In `README.md` and `docs/user/`, remove the HACS badge and the instructions for installing through HACS. Keep or
   add one sentence that an installation made through HACS earlier carries over to the Marketplace on its own. Link
   `my.home-assistant.io/redirect/marketplace_repository/`, never `hacs_repository`.
3. In `AGENTS.md`, change the link `#publishing-through-hacs-here` to `#publishing-in-the-marketplace-here`; the
   section in `blueprint-release` was renamed.

## `local-bootstrap-in-hook` — 2026-12-07

**Check:** `! grep -q 'only reports a checkout that still' AGENTS.md && ! grep -qsE 'reports a checkout that still|tells the agent when the checkout still needs' docs/development/AI_AGENTS.md docs/development/LOCAL_SETUP.md`

On a developer's own machine with mise or uv installed, the session-start hook now runs `script/setup/bootstrap` in
the background for a checkout without a venv, such as each new worktree an agent opens, instead of only telling the
agent to run it. The sync brings the hook; `AGENTS.md` and `docs/` are excluded from it:

1. In `AGENTS.md` › _Outside the dev container_, replace the _On someone's own machine_ bullet with the blueprint's,
   which tells the agent to say the setup runs and to wait for `.local/bootstrap.status`; `script/blueprint-update`
   shows its wording.
2. In `docs/development/AI_AGENTS.md` › _Session start_ and `docs/development/LOCAL_SETUP.md` › _With a coding agent_,
   replace the text saying that such a checkout is only reported with the blueprint's.

## `blueprint-ha-floor` — 2026-12-06

**Check:** `python3 -c 'import json, pathlib, sys, tomllib; p = pathlib.Path(".config/mise/conf.d/project.toml"); env = tomllib.loads(p.read_text(encoding="utf-8")).get("env", {}) if p.exists() else {}; sys.exit(tuple(map(int, json.load(open("hacs.json"))["homeassistant"].split(".")[:2])) < (2026, 11) and not (isinstance(env, dict) and env.get("HA_BLUEPRINT_FLOOR_ACCEPTED") == "2026.11"))'`

`script/ha-version-sync` now checks `hacs.json` against the oldest Home Assistant the synced scripts and agent guidance
support, 2026.11. What needs it: the `pytest-homeassistant` fixtures, which start at 2026.11, and the synced skills and
instructions, which describe the 2026.11 APIs — `async_setup_entry` and its siblings returning nothing, the `native_`
temperature names. A project already on 2026.11 or newer has nothing to do. Below it:

1. Raise `homeassistant` in `hacs.json` to `2026.11.0` or newer — the `pytest-homeassistant` step below says what
   else that takes.
2. Or, to stay below it knowingly, set `HA_BLUEPRINT_FLOOR_ACCEPTED = "2026.11"` under `[env]` in
   `.config/mise/conf.d/project.toml`, which template sync never touches. It names this floor only, so when the
   blueprint raises it, the check fails again.

## `project-skills-in-agents` — 2026-11-30

**Check:** `! for d in .agents/skills/*/; do n=$(basename "$d"); case $n in blueprint-* | ha-*) ;; *) grep -q "skills/$n/SKILL.md" AGENTS.md || echo "$n" ;; esac; done | grep -q .`

Every template sync replaces `.agents/skills/README.md`, so a row for a skill of your own that you added there is gone
after each sync, and `script/skills-check` reports it as unlisted. In an initialised repository it now accepts a skill
whose prefix the blueprint does not ship from `AGENTS.md` instead:

1. For each skill of your own in `.agents/skills/`, add a row with a link to its `SKILL.md` to the routing table in
   `AGENTS.md`, and remove the row from `.agents/skills/README.md` if it is still there.

## `user-docs-mapping` — 2026-11-30

**Check:** `grep -q 'docs-installation-instructions' AGENTS.md`

`blueprint.markdown` maps the Quality Scale `docs-*` rules to `README.md` and `docs/user/`. A repository whose user
documentation lives elsewhere — its own documentation site, an imported layout — now names its own pages instead:

1. Where `docs/user/` does not hold the user documentation, add to `AGENTS.md` which of your pages meets which
   `docs-*` rule, in the shape of the table in `.agents/instructions/blueprint.markdown.instructions.md`.
2. Where it does, the blueprint's table applies as it is: add `user-docs-mapping` to `skipped`.

## `haci-major-pin` — 2026-11-30

**Check:** `test -f .github/workflows/haci-rules.yml && grep -q 'haci Rules Update' AGENTS.md && grep -q 'haci-vendor: [^ ]*@v[0-9]*\.' .agents/instructions/haci.tests.instructions.md`

The agent settings now pin the haci skills to their major tag `v1`, which moves with every 1.x release; the sync brings
the four settings files, the session-start hook and the scripts. What it cannot bring:

1. Copy `.github/workflows/haci-rules.yml` from the blueprint. Workflow files reach a repository through the sync only
   with `TEMPLATE_SYNC_TARGET_PAT`, and this one opens the pull request that keeps
   `.agents/instructions/haci.*.instructions.md` at the release `v1` points at.
2. In `AGENTS.md` › _Agent plugins_, change "pinned to one tag" to "pinned to the major tag `v1`", and say that the
   rules files follow the release that tag points at through the weekly haci Rules Update pull request;
   `script/blueprint-update` shows the blueprint's wording.
3. Run `script/haci-vendor` and commit the rules files, whose marker then names the release.

## `template-sync-pr-outputs` — 2026-11-29

**Check:** `grep -q 'steps.sync.outputs.pr_branch' .github/workflows/template-sync.yml && grep -q 'prune-blueprint --apply --base' .github/workflows/template-sync.yml && grep -q 'is_pr_cleanup: true' .github/workflows/template-sync.yml`

The steps after the sync worked on the oldest open sync pull request instead of the one the run created, and the
prune step did not know the base branch, so it could neither keep files the project already had nor carry its own
lines over. `template-sync.yml` is excluded from the sync:

1. Copy the blueprint's changes to _Sync from blueprint template_ (`id: sync`, `is_pr_cleanup: true`), _Keep this
   repository's newer versions_ and _Drop blueprint-only files_ (both read `steps.sync.outputs`, the prune step passes
   `--base`); `script/blueprint-update` shows them in context.
2. Close the template sync pull requests that are still open; the next run opens one with the blueprint's whole
   state.

## `project-owned-ignores` — 2026-11-29

**Check:** `script/markdown-check >/dev/null 2>&1 && test -f .claude/settings.project.json`

Markdown a project keeps away from Prettier and markdownlint now lives in `.markdownignore`, and its own Claude Code
allow rules in `.claude/settings.project.json`; the sync replaces `.prettierignore`, `.markdownlint-cli2.jsonc` and
`.claude/settings.json`. A sync with the step above carries the ignores over by itself and names the allow rules in
its pull request. Where a sync merged before that, both were dropped:

1. Find the last commit before that sync was merged, for example `git log --oneline -- .markdownignore` and the
   commit before the one that added the file.
2. Run `script/prune-blueprint --apply --base <that commit>`. It writes the lines that commit's `.prettierignore` and
   `.markdownlint-cli2.jsonc` had and the blueprint's lack into `.markdownignore`; remove any you had added by hand.
3. It also names each allow rule that commit's `.claude/settings.json` had and the blueprint's lacks. Some are rules
   the blueprint withdrew; move only your own into `.claude/settings.project.json`, then run `script/setup/bootstrap`.

## `retired-skills` — 2026-11-29

**Check:** `! script/prune-blueprint 2>&1 | grep -q 'which the blueprint retired'`

The sync adds and updates files but never deletes one, so the skills that moved into the haci plugins stayed in
`.agents/skills/` next to them. `script/prune-blueprint` now removes them, on the sync branch too, unless
`.templatesyncignore` lists a copy you keep. This replaces the deletion in the `haci-*` steps below; their `AGENTS.md`
changes still apply.

1. Run `script/prune-blueprint --apply`.

## `haci-publish-skills` — 2026-11-25

**Check:** `test ! -e .agents/skills/ha-marketplace && test ! -e .agents/skills/ha-release && ! grep -qE 'skills/ha-(marketplace|release)/' AGENTS.md && grep -q 'blueprint-release' AGENTS.md`

Publishing is now `haci-marketplace` in the `haci-publish` plugin (`/haci-publish:haci-marketplace` in Claude Code),
and `ha-release` is renamed `blueprint-release` (`/blueprint-release`), which also took this repository's own release
path from the old marketplace skill: the ZIP asset, the draft release, the CI gates and the README template.

1. Delete `.agents/skills/ha-marketplace/` and `.agents/skills/ha-release/` where the sync left them. A copy you kept
   in `.templatesyncignore` has its counterpart now; drop the copy or the entry, and rename an entry for `ha-release`
   to `blueprint-release`.
2. In `AGENTS.md`, point the routing rows for commit messages and publishing at `blueprint-release` and
   `haci-marketplace` (plugin `haci-publish`), fix the link to `branches-and-pull-requests.md`, and name
   `haci-marketplace` in _Agent plugins_.
3. Run `script/setup/agent-plugins`.

## `haci-build-skills` — 2026-11-25

**Check:** `for s in entity-platform service-action config-flow translations user-experience coordinator-debug; do test ! -e .agents/skills/ha-$s || exit 1; done && ! grep -qE 'skills/ha-(entity-platform|service-action|config-flow|translations|user-experience|coordinator-debug)/' AGENTS.md && grep -q 'blueprint-dev-instance' AGENTS.md && grep -q 'haci-entity-platform' AGENTS.md`

The building skills are now the `haci-build` plugin: `haci-entity-platform`, `haci-service-action`,
`haci-config-flow`, `haci-translations`, `haci-user-experience` and `haci-coordinator-debug`; in Claude Code they are
`/haci-build:haci-entity-platform` and so on. Their Home Assistant rules arrive as eight more `haci.*.instructions.md`
files (`entities`, `service-actions`, `services-yaml`, `config-flow`, `manifest`, `translations`, `coordinator`,
`diagnostics`), and the `blueprint.*` file beside each keeps only this repository's additions. Running and reading the
development instance — `script/develop`, `script/ha`, `config/.storage/` — is the new skill `blueprint-dev-instance`.
OpenCode now loads the plugins from the catalog URLs in `opencode.json`.

1. Delete `.agents/skills/ha-entity-platform/`, `ha-service-action/`, `ha-config-flow/`, `ha-translations/`,
   `ha-user-experience/` and `ha-coordinator-debug/` where the sync left them. A copy you kept on purpose in
   `.templatesyncignore` has its `haci-` counterpart now; drop the copy or the entry. A `blueprint.*` instructions file
   you own there lost its Home Assistant part to the `haci.*` file; keep only your additions.
2. In `AGENTS.md`, point those routing rows at the `haci-` names (plugin `haci-build`) with their `haci.*` rules files,
   name `haci-config-flow` for `manifest.json` and `haci-coordinator-debug` for diagnostics, add the row for
   `blueprint-dev-instance`, and point the `config/.storage/` decision table and the run-loop rules at it. In _Agent
   plugins_, name the `haci-build` skills and `opencode.json`.
3. Run `script/setup/agent-plugins`.

## `haci-quality-skills` — 2026-11-24

**Check:** `test ! -e .agents/skills/ha-modern-apis && test ! -e .agents/skills/ha-breaking-changes && test ! -e .agents/skills/ha-quality-review && ! grep -qE 'skills/ha-(modern-apis|breaking-changes|quality-review)/' AGENTS.md && grep -q 'haci-breaking-changes' AGENTS.md`

`ha-modern-apis`, `ha-breaking-changes` and `ha-quality-review` are now `haci-modern-apis`, `haci-breaking-changes`
and `haci-quality-review` in the `haci-quality` plugin, next to `haci-testing`; in Claude Code they are
`/haci-quality:haci-modern-apis` and so on. The Home Assistant rules for repair issues arrive as
`.agents/instructions/haci.repairs.instructions.md`, written by `script/haci-vendor`, and `blueprint.repairs` keeps
only this repository's additions. Bumping the Home Assistant version moved to `blueprint-tooling`.

1. Delete `.agents/skills/ha-modern-apis/`, `.agents/skills/ha-breaking-changes/` and `.agents/skills/ha-quality-review/`
   where the sync left them. A copy you kept on purpose in `.templatesyncignore` has its `haci-` counterpart now; drop
   the copy or the entry.
2. In `AGENTS.md`, point the routing rows for repairs, breaking changes, the Quality Scale audit and deprecations at
   the `haci-` names (plugin `haci-quality`), add `haci.repairs` beside `blueprint.repairs`, and replace every other
   link into the three old skill directories with the new name. In the _Agent plugins_ section name the three skills,
   and add the rows for the target tier and the Home Assistant virtualenv to its table.
3. Run `script/setup/agent-plugins`.

## `haci-testing` — 2026-11-23

**Check:** `test ! -e .agents/skills/ha-testing && ! grep -q 'skills/ha-testing/' AGENTS.md && grep -q 'haci-testing' AGENTS.md`

The testing skill is now `haci-testing` in the `haci-quality` plugin, which the synced agent settings enable; in Claude
Code it is `/haci-quality:haci-testing`. Its Home Assistant rules arrive as `.agents/instructions/haci.tests.instructions.md`,
written by `script/haci-vendor` from the pinned tag, and `blueprint.tests` keeps only this repository's layout, fixtures
and commands.

1. Delete `.agents/skills/ha-testing/` where the sync left it. A copy you kept on purpose in `.templatesyncignore` has
   `haci-testing` as its counterpart now; drop the copy or the entry.
2. In `AGENTS.md`, change the routing row for tests to `haci-testing` (plugin `haci-quality`) with the rules
   `blueprint.tests` and `haci.tests`, and in the _Agent plugins_ section name `haci-testing` and the `haci.*` rules
   files that `script/haci-vendor` writes.
3. Run `script/setup/agent-plugins` to install the plugin.

## `agent-plugins` — 2026-11-23

**Check:** `grep -q 'ha-custom-integration-skills' AGENTS.md && ! grep -qE 'skills/(ha-grill|ha-planning|ha-issue-triage|blueprint-change-review)/' AGENTS.md && ! grep -q 'and the review below ran' AGENTS.md && test ! -e .agents/skills/ha-grill && test ! -e .agents/skills/ha-planning && test ! -e .agents/skills/ha-issue-triage && test ! -e .agents/skills/blueprint-change-review && test ! -e .claude/commands/issues.md && test ! -e .github/skills/issues && ! grep -q 'Review before a commit and before a pull request leaves draft' AGENTS.md`

Interviewing, planning and backlog triage are now plugins from
[ha-custom-integration-skills](https://github.com/jpawlowski/ha-custom-integration-skills) that a developer can turn
off: `haci-grill` and `haci-planning` (`haci-plan`), backlog triage with `haci-issue-triage` and `haci-issues`, which
replaces the `/issues` command (`haci-triage`, off by default), and the review pass `haci-change-review` (`haci-review`),
which now runs once before a push instead of before every commit. The sync brings the agent settings that pin and
enable them and `script/setup/agent-plugins`, which bootstrap runs; recording decisions moves to the new
`blueprint-decisions` skill. In Claude Code they are invoked as `/haci-plan:haci-grill` and so on.

1. Delete `.agents/skills/ha-grill/`, `.agents/skills/ha-planning/`, `.agents/skills/ha-issue-triage/`,
   `.agents/skills/blueprint-change-review/`, `.claude/commands/issues.md` and `.github/skills/issues/` where the sync
   left them. A copy you kept on purpose in
   `.templatesyncignore` has its `haci-` counterpart now; drop the copy or the entry.
2. In `AGENTS.md`, replace their routing rows with the `blueprint-decisions` row; if you took the earlier step
   `change-review-pass`, also remove the section _Review before a commit and before a pull request leaves draft_ and
   the words "and the review below ran" in the draft bullet; carry over the section _Agent
   plugins_ with its table and the critical files, and point _Decisions_ and _Scope of a change_ at the new names.
3. Run `script/setup/agent-plugins`.

## `release-notes-sentence-case` — 2026-11-22

**Check:** `! grep -qE "What's New|More Reliable|Updated Dependencies" release-please-config.json`

The release notes sections are now in sentence case, like every heading in Home Assistant: 🎉 What's new,
⚡ More reliable and 📦 Updated dependencies. `release-please-config.json` is not synced: rename those sections in its
`changelog-sections`, and in the table in `docs/development/RELEASE.md`.

## `release-notes-sections` — 2026-11-22

**Check:** `grep -q '"type": "build"' release-please-config.json && grep -q 'include-v-in-tag' release-please-config.json`

The release notes are what users read in the update dialog, so their sections now speak to users: 🎉 What's New,
🐛 Fixed, ⚡ More Reliable, and 📦 Updated Dependencies for the new commit type `build`. The sync brings `build` to
commitlint and Renovate, which now commits an update of a library in `manifest.json` → `requirements` as `build`.
`release-please-config.json` is not synced: copy the blueprint's `changelog-sections` and add
`"include-component-in-tag": false` and `"include-v-in-tag": true`, which pin the tag format at `v1.2.3`. Without the
`build` section those commits stay out of the changelog. The table in `docs/development/RELEASE.md` names the
sections too.

## `lessons-routing` — 2026-11-22

**Check:** `grep -q 'A fixed bug stays fixed' AGENTS.md && grep -q 'never only in your own memory' AGENTS.md && grep -q '^| .*blueprint-lessons/SKILL.md' AGENTS.md`

The sync brings the skill `blueprint-lessons` — where a lesson from a fixed bug or a repeated correction goes so the
next agent does not repeat it, and when to create or extend a project skill. `AGENTS.md` is not synced: carry over
the routing row, the paragraph _A fixed bug stays fixed_ under _Scope of a change_, and the rewritten paragraph on a
permanent change of approach under _When instructions conflict with a request_. From now on `script/skills-check`
fails while a project instructions file — one not named `blueprint.*` — has no row in the routing table.

## `decision-records` — 2026-11-22

**Check:** `test ! -e docs/development/DECISIONS.md && test -f docs/development/decisions/README.md && grep -q 'docs/development/decisions' AGENTS.md`

Decisions are now one record per file in `docs/development/decisions/`, with an index `script/decisions` writes and
checks — see [`blueprint-decisions`](../../blueprint-decisions/references/decision-records.md). The script arrives through the sync and
passes while the old single file is still there; `docs/` and `AGENTS.md` are not synced:

1. Move each entry of `docs/development/DECISIONS.md` this project made into a record of its own, keeping its text,
   with `status: accepted` and `migrated-from: docs/development/DECISIONS.md`; name it after the entry's date.
2. Drop the four entries headed "Template initialization" and the "Future Considerations" section, if the developer
   agrees: they came with the blueprint and restate Home Assistant conventions the instructions files already hold.
3. Delete `docs/development/DECISIONS.md` and run `script/decisions`, which writes the index.
4. Carry over the _Decisions_ paragraph in the blueprint's `AGENTS.md` (section _Documentation_), and point the
   project's own mentions of `DECISIONS.md` at the new folder.

## `template-sync-prune` — 2026-11-22

**Check:** `grep -q 'prune-blueprint --apply' .github/workflows/template-sync.yml && test ! -e script/import-overlay`

The sync brings every file the blueprint adds, including the ones that only make sense in the blueprint itself — now
`script/import-overlay` and its test. The blueprint's `template-sync.yml` gained a step _Drop blueprint-only files_
that runs `script/prune-blueprint --apply` on the sync branch, so such files never reach `main`. The workflow is
excluded from the sync:

1. Copy that step from the blueprint's `template-sync.yml` to the end of this repository's; `script/blueprint-update`
   shows it in context.
2. Run `script/prune-blueprint --apply` once, for what earlier syncs already brought.

## `branch-and-pr-rules` — 2026-11-22

**Check:** `grep -q 'Commits, branches and pull requests' AGENTS.md`

The blueprint now has rules for branches and pull requests: branch names, one logical change per pull request,
force push only with a lease, and pushing only when asked. The procedures — updating a branch from `main`, conflicts,
splitting mixed work, stacked pull requests — arrive through the sync in `blueprint-release`. `AGENTS.md` is not synced:
replace its _Commits_ section with the blueprint's _Commits, branches and pull requests_, keeping anything this
repository added there.

## `translation-test` — 2026-11-22

**Check:** `test -f tests/test_translations.py`

Optional. Copy `tests/test_translations.py` from the blueprint (`tests/` is never synced) and replace the
blueprint's domain in its `const` import. It checks what hassfest does not: a state translation for every enum and
select option, a display name for every attribute the integration adds, and no key in another language file that
`en.json` lacks. It uses the `init_integration` fixture from the blueprint's `tests/conftest.py` — copy that fixture
too if this repository's conftest has none. A failure after copying lists the keys this integration still lacks.

## `ux-skill-routing` — 2026-11-22

**Check:** `grep -qE 'ha(ci)?-user-experience' AGENTS.md`

The sync brings the skill `ha-user-experience` and corrected rules in `blueprint.entities`. `AGENTS.md` is not
synced, so carry over two changes from the blueprint's `AGENTS.md`: the routing row above the `tests` row — agents
that only read the routing table otherwise never load the skill — and the _Entity metadata_ contract, which now
points to `blueprint.entities` for its exceptions instead of listing them.

## `readme-marketplace-markers` — 2026-11-22

**Check:** `grep -q 'ha-marketplace:exclude-start' README.md`

The Marketplace shows the README on the repository page, next to its own install button. Put what is only for GitHub —
the install badge and its fallbacks, a Codespaces blurb, the contributing section — between
`<!-- ha-marketplace:exclude-start -->` and `<!-- ha-marketplace:exclude-end -->`; GitHub renders nothing for them.
`README.md` is never synced, so copy the placement from the blueprint's `README.template.md`, and copy
`tests/test_readme_markers.py`, which checks that the markers pair up. Optional, and the reasoning is in
`haci-marketplace`.

## `release-zip-asset` — 2026-11-22

**Check:** `jq -e '.zip_release == true and (.filename | type == "string") and .hide_default_branch == true' hacs.json && jq -e '.packages["."] | .draft == true and .["force-tag-creation"] == true' release-please-config.json`

Every release now carries a ZIP of `custom_components/<domain>/` as a release asset, and `hacs.json` tells the
Marketplace to install from it. A source archive has no download count, an asset does. The sync brings the
`release-asset` job in `release-please.yml`. Until this step is done it attaches nothing and only publishes the
release, because `hacs.json` and `release-please-config.json` are not synced:

1. Add `"zip_release": true`, `"filename": "<domain>.zip"` and `"hide_default_branch": true` to `hacs.json`. The
   default branch has no release asset, so it must not be offered for install.
2. Add `"draft": true` and `"force-tag-creation": true` to the `"."` package in `release-please-config.json`. The
   release then stays a draft until the job has attached the asset, so no user is offered a version whose ZIP is
   not there yet; a failed job leaves a draft to re-run, not a broken release.
3. If this repository customised `release-please.yml`, copy the blueprint's `release-asset` job and the `outputs` and
   `id: release` it relies on.
4. Land all of it in the same pull request. Older releases keep installing from the source tree: the Marketplace
   reads `hacs.json` from the tag of the version it installs. `script/tests/test_hacs_json.py`, which the sync
   brings, fails CI while the keys of steps 1 and 2 do not match.

`haci-marketplace` has the reasoning.

## `test-timeout` — 2026-11-21

**Check:** `grep -q '^timeout = ' pyproject.toml && grep -q -- '--picked' .vscode/tasks.json`

Like Home Assistant Core, every test now fails after 10 seconds instead of hanging a whole run, and VS Code gets tasks
for the changed tests and for snapshot updates. Neither file is synced:

1. Add `timeout = 10` under `[tool.pytest.ini_options]` in `pyproject.toml` (`pytest-timeout` is installed already).
2. Copy the blueprint's `Run Changed Tests` and `Update Test Snapshots` tasks into `.vscode/tasks.json`.

## `ha-environments` — 2026-11-21

**Check:** `grep -q 'script/ha-env' .vscode/tasks.json`

The sync brings `script/ha-env`, the environment-aware `script/setup/bootstrap` and `script/develop`, and the prompt
hook; `minimum` stays the default and `latest` or `beta` are added on demand
([`CUSTOMIZATION.md`](../../../../docs/development/CUSTOMIZATION.md#testing-against-a-newer-home-assistant)).

1. Run `script/setup/bootstrap` once, then `bash .devcontainer/setup-shell.sh`. The first moves the venv to one
   directory per Home Assistant version inside the same volume, the second brings the `ha-env` alias and the prompt
   hook into `.bashrc` and `.zshrc` — no container rebuild.
2. Copy the blueprint's `Run Home Assistant (Environment)`, `Switch`, `Add` and `Refresh Home Assistant
Environment(s)` and `Pin Home Assistant Version (custom Environment)` tasks and the `inputs` block into
   `.vscode/tasks.json`, which the sync leaves alone.

## `pytest-homeassistant` — 2026-11-21

**Check:** `! grep -rq pytest_homeassistant_custom_component tests/ && script/ha-version-sync >/dev/null 2>&1 && python3 -c 'import json, sys; sys.exit(tuple(map(int, json.load(open("hacs.json"))["homeassistant"].split(".")[:2])) < (2026, 11))'`

The sync replaces `pytest-homeassistant-custom-component` in `requirements_test.txt` with Home Assistant's own
`pytest-homeassistant`, which starts at 2026.11. `tests/` and `hacs.json` are not synced, so until this is done
`script/test` fails on the imports and `script/setup/bootstrap` finds no plugin release for your minimum:

1. Raise `homeassistant` in `hacs.json` to `2026.11.0`. Users on an older Home Assistant get no further updates, so
   name the new minimum in your changelog; it is not a breaking change on its own
   (`haci-breaking-changes`).
2. Replace `pytest_homeassistant_custom_component` with `pytest_homeassistant` in every import under `tests/`.
3. Delete the autouse `auto_enable_custom_integrations` fixture from `tests/conftest.py` — the new `hass` fixture
   loads custom integrations itself.
4. Move recorded payloads to `tests/fixtures/`: `load_fixture()` now resolves there, no longer next to the test file.
5. Add `-p no:respx` to `addopts` under `[tool.pytest.ini_options]` in `pyproject.toml`. Some Home Assistant releases
   otherwise abort the test run with "httpx was already imported".
6. Run `script/setup/bootstrap`, which rebuilds the virtual environment for the new Home Assistant version, then
   `script/test`.

To stay below 2026.11 instead, record this step as skipped, accept the floor as the `blueprint-ha-floor` step above
says, and keep the old pin as
[`CUSTOMIZATION.md`](../../../../docs/development/CUSTOMIZATION.md#staying-on-an-older-home-assistant-version)
describes — including the 2026.11 APIs from the synced skills that such a repository must not adopt.

## `upstream-rename` — 2026-11-02

**Check:** `grep -q 'jpawlowski/ha-integration-blueprint' .github/workflows/template-sync.yml`

The blueprint moved from `jpawlowski/hacs.integration_blueprint` to `jpawlowski/ha-integration-blueprint`. GitHub
redirects the old name, so the sync keeps working, but only for as long as nobody claims that name again. Replace the
old name in `source_repo_path` of this repository's `template-sync.yml`; the workflow is excluded from the sync.

## `brand-images` — 2026-11-02

**Check:** `ls custom_components/*/brand/icon.png`

Replace `custom_components/<domain>/brand/` with the product's images — what is required:
`haci-marketplace`. `custom_components/` is never synced, so only new repositories get the blueprint's placeholder. Once the file exists,
the HACS validation in `validate.yml` stops skipping its `brands` check.

## `root-gitignore` — 2026-11-02

**Check:** `grep -qE '^![^/]+/$' custom_components/.gitignore && ! grep -qxF '.gitignore' .templatesyncignore`

The root `.gitignore` is now template-synced and no longer generated from toptal, whose unanchored patterns such as
`image`, `tts` and `lib` hid integration platforms of that name. Opt in in this order: first create
`custom_components/.gitignore` containing `!<domain>/`, then delete the `.gitignore` line from `.templatesyncignore`.
The other way round, Git silently ignores every new file in the integration, and already tracked files hide that.
Move anything this repository added to its root `.gitignore` into `custom_components/.gitignore` or
`.git/info/exclude` first — the next sync overwrites the root file.

## `squash-pull-requests` — 2026-11-01

**Check:** `gh api "repos/{owner}/{repo}" --jq '.allow_merge_commit == false' | grep -q true`

The blueprint's `main` ruleset now takes every change through a pull request, admins included — squash by default,
rebase for a pull request whose commits each pass the commit rules — and a new workflow `pr-title.yml` checks the
title, which becomes the squash commit, and reports whether each commit would survive a rebase.
Ask the developer whether they want that: if so, copy the workflow (`script/blueprint-update` lists it) and run
`script/setup/github`; if not, follow _Want it less strict?_ in `docs/development/REPOSITORY_SETUP.md` of the
blueprint and record the step as skipped.

## `lint-and-test-check` — 2026-11-01

**Check:** `! gh api "repos/{owner}/{repo}/rules/branches/main" --jq '.[].parameters.required_status_checks[]?.context' 2>/dev/null | grep -qx Ruff`

The lint workflow's job is now called _Lint and test_ and also runs `script/type-check` and `script/test`. A ruleset
or branch protection that still requires the old `Ruff` check waits for it forever and blocks every pull request:
replace it with `Lint and test` — `script/setup/github` does that for the `main` ruleset it manages.

## `repository-settings` — 2026-11-01

**Check:** `gh api "repos/{owner}/{repo}/rulesets" --jq 'map(.name) | index("main") != null' | grep -q true`

Run `script/setup/github --dry-run`, show the developer what it would change, and run it without the flag once they
agree. It changes security, merge and workflow settings and imports the `main` ruleset;
`docs/development/REPOSITORY_SETUP.md` in the blueprint explains each setting and what it costs on a private
repository. Run it again once a private repository is made public. On GitHub Free a private repository has no
rulesets: leave this step open, not in `skipped`, until the repository is public or on a paid plan and the script has
run again. The new workflows `codeql.yml` and `secret-history-scan.yml` arrive through the sync only with a
`TEMPLATE_SYNC_TARGET_PAT`; otherwise `script/blueprint-update` lists them as new files to copy.

## `blueprint-identity` — 2026-11-01

**Check:** `grep -q '"identity"' .agents/blueprint-update.json`

Record this repository's names in `.agents/blueprint-update.json`, as `initialize.sh` now does for a new one:
`"identity": {"domain": …, "title": …, "prefix": …, "owner": …, "repository": …, "author": …}` beside `reviewed`.
Without it `script/blueprint-update` infers them from the manifest, the coordinator class and `LICENSE`, and a renamed
class lets the blueprint's own class prefix through into the diff. The values are what `initialize.sh` asked for:
the domain, the title, the class prefix, the GitHub owner and repository name, and the author.

## `template-sync-guard` — 2026-11-01

**Check:** `grep -q template-sync-guard .github/workflows/template-sync.yml`

Copy the step _Keep this repository's newer versions_ from the blueprint's `template-sync.yml` to the end of this
repository's; `script/blueprint-update` shows it in context. Without it, a sync lowers every version this repository's
Dependabot or Renovate raised further than the blueprint has. The script it calls, `script/template-sync-guard`,
already arrives through the sync — only the workflow is excluded.

## `mise-project-tools` — 2026-11-01

**Check:** `grep -qxF '.config/mise/conf.d/project.toml' .templatesyncignore`

Add `.config/mise/conf.d/project.toml` to `.templatesyncignore`, in the section for project-owned files. It is where
this repository's own command-line tools go; `mise.toml` holds the blueprint's and is overwritten by the sync.
Create the file from the blueprint's copy if the project wants a tool of its own now.

## `agents-md-outside-container` — 2026-11-01

**Check:** `grep -q '^## Outside the dev container' AGENTS.md && grep -q 'never wait for an answer' AGENTS.md`

Carry over three changes to `AGENTS.md`: the CLI tools paragraph now names `mise.toml` instead of the dev container,
_Commands you run yourself never wait for an answer_ joined the validation section, and _Outside the dev container_
is new. They tell agents how the repository works in a cloud session or on a machine without the dev container.
`script/blueprint-update` shows all three as hunks.
