# Working with AI coding agents

This repository is set up for several coding agents at once — GitHub Copilot (VS Code and CLI), Claude Code, Codex
CLI, and OpenCode. Their shared instructions live in `AGENTS.md`; what follows is the workflow around them and where
each agent's own configuration is kept.

## Human Review and Transparency

An agent prepares a draft; that does not establish that the integration is understood, tested, or ready to
publish. Before merging, review the diff and accurately record which checks, automated tests, and real-device tests were
performed. If review is partial or some behavior could not be tested, document that limitation instead of implying full
verification.

Before they push, agents run a review pass of their own over the commits since the last one — simplify, run the gates again, then a review in a context that
did not write the change (`haci-change-review`, from the `haci-review` plugin). It is
recorded as _Agent review_ in the pull request, and it does not replace yours.

Extensive AI assistance is acceptable for a community custom integration. See [`AI_POLICY.md`](../../AI_POLICY.md) for
the project's approach to AI use, transparency, and informed user choice. Do not use this workflow for autonomous
contributions to an Open Home Foundation repository, where the official OHF AI Policy applies.

## Reviewing an agent's changes

After an agent opens a draft pull request — the workflow below is written for the GitHub Copilot Coding Agent, which runs in GitHub Actions, but the review steps apply to any agent that hands you a branch:

1. **Open the PR branch in Codespaces**
   - Navigate to the pull request on GitHub
   - Click "Code" → "Create codespace on `branch-name`"
   - Codespace starts with all dependencies pre-installed (see [CODESPACES.md](CODESPACES.md))

2. **Start Home Assistant**
   - Run `./script/develop` in the terminal
   - Port 8123 forwards automatically (forwarded URL appears in notification)
   - Click the forwarded port URL to open HA in browser

3. **Test the integration**
   - Run the relevant automated tests using `script/test`
   - Add the integration via Home Assistant UI
   - Verify entities appear correctly
   - Test functionality with your actual device/service
   - Check logs: `config/home-assistant.log` or live in terminal

4. **Iterate if needed**
   - Comment on the PR with `@copilot` to request changes
   - Or make manual adjustments and commit to the PR branch
   - Stop Codespace when done to save free hours

> [!NOTE]
> Copilot Agent runs in GitHub Actions (ephemeral environment), so it cannot provide live web access to Home Assistant during development. Manual testing in Codespaces is required.

For detailed Codespaces usage, troubleshooting, and resource management, see [CODESPACES.md](CODESPACES.md).

## Tips

- Start simple - get a working prototype first
- Use `@copilot` in PR comments to iterate
- Review every iteration before merging and keep the PR's verification context accurate
- Break large changes into multiple PRs

## Agent Configuration Matrix (Vendor-Supported)

Use this matrix to keep security/approval behavior in real, vendor-supported
configuration files rather than in instruction prose.

| Agent                   | Policy and hook configuration                                                                                       | Shared hook implementation             | Notes                                                                                                           |
| ----------------------- | ------------------------------------------------------------------------------------------------------------------- | -------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| Copilot / VS Code agent | VS Code approval settings plus [.claude/settings.json](../../.claude/settings.json) for local lifecycle hooks       | [.agents/hooks/](../../.agents/hooks/) | VS Code currently ignores hook matchers, so every shared hook must safely ignore unrelated calls.               |
| Copilot CLI             | CLI defaults plus [.claude/settings.json](../../.claude/settings.json)                                              | [.agents/hooks/](../../.agents/hooks/) | The GitHub-hosted coding agent only reads `.github/hooks/`; this repository does not duplicate its local hooks. |
| Claude Code             | Managed policy plus project hooks in [.claude/settings.json](../../.claude/settings.json)                           | [.agents/hooks/](../../.agents/hooks/) | The project settings repeat the managed protections, so they hold outside the container too.                    |
| Codex CLI               | Sandbox defaults plus project hooks in [.codex/hooks.json](../../.codex/hooks.json)                                 | [.agents/hooks/](../../.agents/hooks/) | Codex asks the user to trust changed project hooks before executing them.                                       |
| OpenCode                | Managed policy, [opencode.json](../../opencode.json) and a plugin in [.opencode/plugins/](../../.opencode/plugins/) | [.agents/hooks/](../../.agents/hooks/) | Requires OpenCode 2; version 1 silently ignores both the plugin and the managed `permissions` list.             |
| Gemini                  | Not configured                                                                                                      | —                                      | Not part of the default devcontainer experience.                                                                |

Codex loads 32 KiB of project instructions unless `project_doc_max_bytes` says otherwise, and cuts off the rest.
This repository's `AGENTS.md` is larger, so [.codex/config.toml](../../.codex/config.toml) raises the limit for a trusted
project, as do the dev container's Codex defaults and `script/second-review`, whose export is never trusted. Elsewhere
an untrusted checkout still gets the first 32 KiB only. `script/tests/test_codex_doc_limit.py` holds the three values
together and `AGENTS.md` below them.

### Editor extensions

The dev container installs every agent's command-line tool but none of their VS Code extensions.
[`.vscode/extensions.json`](../../.vscode/extensions.json) recommends all of them — `anthropic.claude-code`,
`GitHub.copilot-chat`, `openai.chatgpt` and `sst-dev.opencode`, which also installs itself when `opencode` runs in the
integrated terminal — so VS Code offers them when the repository is opened. Pick yours under _Workspace
Recommendations_ in the Extensions view rather than installing all at once. A project that settles on one agent
narrows the list as described in [`CUSTOMIZATION.md`](CUSTOMIZATION.md#recommended-and-required-extensions).

If you edit the instructions and skills under `.agents/` with VS Code's chat,
`ms-vscode.vscode-chat-customizations-evaluations` checks them the way VS Code loads them.

### Practical rule

- Put policy and defaults in vendor config files first.
- Protect a path in [managed-settings.json](../../.devcontainer/claude-code/managed-settings.json), the project
  [.claude/settings.json](../../.claude/settings.json), both OpenCode configs ([managed](../../.devcontainer/opencode/opencode.json)
  and [project](../../opencode.json)) and both copies of `chat.tools.edits.autoApprove` together. The managed files
  apply only inside the dev container; the project files carry the same protection to a local or cloud session. `script/skills-check` fails when they disagree and prints the missing entry in each tool's syntax.
- Keep markdown instruction files for workflow guidance only.

**Your project's own Claude Code allow rules** go in `.claude/settings.project.json`, not in `.claude/settings.json`,
which template sync replaces and agents may not edit. The file holds `{"permissions": {"allow": [...]}}` and nothing
else; `script/setup/bootstrap` adds its rules to the gitignored `.claude/settings.local.json`, so every maintainer and
every cloud session that bootstraps gets them. The merge only adds: a deny rule in `.claude/settings.json` still wins,
and a rule you remove from the project file stays in each local file until it is removed there too.

Claude Code, Codex, OpenCode, VS Code, and Copilot CLI all support lifecycle hooks. The configuration paths differ, but the
commands here converge on `.agents/hooks/` so security behavior is implemented and tested once. Agent workflows such as backlog triage ship as plugins instead
(the `haci-triage` plugin), pinned to the major tag `v1` in four files that move together:
[.claude/settings.json](../../.claude/settings.json), [.github/copilot/settings.json](../../.github/copilot/settings.json),
[.codex/config.toml](../../.codex/config.toml) and [opencode.json](../../opencode.json). OpenCode has no plugin
marketplace; it loads the skills from one catalog URL per enabled plugin in `opencode.json` → `skills` and fetches
them each time it starts, so it needs network access then — a catalog whose `index.json` cannot be fetched is dropped
for that session. `script/setup/agent-plugins --check` fails when the four files disagree.

`v1` moves with every 1.x release of the skills, so a fix there reaches this repository without a pull request:
the session-start hook notices that `v1` points at another commit than the marketplace Claude Code installed, and
updates the plugins in the background, Codex's in the same run. The check reads Claude Code's install, so on a machine
with Codex alone it notices nothing until `script/setup/agent-plugins` runs; Copilot refreshes from its own settings,
which has not been verified for a moved tag. Where Claude Code had added the marketplace from the project settings
itself, that update installs the plugins at local scope, as bootstrap does. The rules copied into `.agents/instructions/haci.*.instructions.md` are files in this repository, so they
follow through a pull request the weekly haci Rules Update workflow opens; until it is merged, the hook says the rules
are behind. Renovate proposes only the next major tag, `v2`, which may break what the skills expect from a project.

Copilot CLI installs the plugins from `.github/copilot/settings.json` itself, but only in a folder it trusts: confirm
the trust prompt once, or pass `--trust-folder` with `-p`. The session that installs them does not see them yet; the
next one does. `copilot plugin list` shows them as disabled, because they are enabled for this project only.
These agent lifecycle hooks are unrelated to `script/hooks/`, which customizes the repository's validation scripts.

Where the plugins come from, per tool:

- **Copilot Chat in VS Code** installs them from `.github/copilot/settings.json`, as Copilot CLI does; they show up
  from the next chat session on.
- **Claude Code on your own machine** adds the marketplace from `.claude/settings.json` by itself once the folder is
  trusted, in the background at session start, so the first prompt of a session can come before the skills are
  listed. `script/setup/agent-plugins` installs them at local scope, which writes `.claude/settings.local.json`; that
  file then wins over the project settings, so after a pull that moves the pin, or when `v1` moves on, the
  session-start hook updates the plugins in the background, and the new release loads from the next session on.
- **A Claude Code cloud session** does not add marketplaces a repository declares, and reads its skill list once, when
  it starts. The session-start hook therefore installs the plugins in the foreground before anything else, which
  takes seconds; bootstrap then runs in the background as before. If that install fails, the hook says so and points
  the agent at the skills' `SKILL.md` files under `~/.claude/plugins/marketplaces/`.

### Session start

Every agent runs [`session-start.sh`](../../.agents/hooks/session-start.sh) when a session begins, so a checkout works
without the dev container. Only one step runs in front of the session: in a Claude Code cloud session, which starts
on a fresh machine each time, it installs the agent plugins (seconds, at most two minutes), because the session reads
its skills once; then it runs `script/setup/bootstrap` in the background, which installs mise from its GitHub release
(checksum-verified). Everywhere else a checkout without a venv — each new worktree an agent opens on your machine —
runs `script/setup/bootstrap` in the background for that checkout alone, never the main checkout of a worktree: each
worktree resolves its own `.venv` and keeps its own active Home Assistant environment. A checkout that is set up gets
the tools [`mise.toml`](../../mise.toml) pins checked in the background and plugins whose pin moved updated. Both scripts record their state, with the PID, in
`.local/<script>.status`, so a run in progress is waited for and a dead one is not mistaken for it. Every later command
of the session applies `mise env` — the pinned tools and the Home Assistant venv; OpenCode has no session-start event,
so its plugin runs the script when it loads and applies `mise env` to every shell. Codex cloud builds its environment from the repository; `AGENTS.md` names the setup script it should
record. After pulling this change, Codex asks once to trust the changed `.codex/hooks.json`.

**Optional, for Claude Code cloud environments:** a cloud environment on claude.ai/code has a _Setup script_ field
that runs before Claude Code starts, and its result is kept as a snapshot when it finishes within about five minutes.
Pasting this line there makes every session start from a finished environment instead of setting it up in the
background:

```bash
for repo in /home/user/*/; do [ -x "${repo}script/setup/claude-code-cloud" ] && "${repo}script/setup/claude-code-cloud"; done; exit 0
```

[`script/setup/claude-code-cloud`](../../script/setup/claude-code-cloud) installs everything bootstrap does and
reports how long it took; above four and a half minutes the snapshot may be skipped, and each session then waits for
the whole setup before it starts. The session-start hook still runs bootstrap in the background, which only brings
the snapshot up to date after a pull.

### Previewing Home Assistant

[`.claude/launch.json`](../../.claude/launch.json) tells the Claude desktop app how to start Home Assistant
(`script/develop`, port 8123) for its browser pane, so Claude can look at the UI it is changing. It sets `HA_PORT`,
so the pane never shows another checkout's instance: while port 8123 is taken, that start fails. That is a desktop
feature: a Claude Code cloud session documents no preview of a server running in its machine, and Codex, OpenCode
and Copilot have no counterpart. There, `script/ha` is how an agent inspects the running instance.

### Push gate

Every push, by a person or an agent, goes through [`script/push-gate`](../../script/push-gate), which prek installs
as git's pre-push hook. It accepts only the checked-out HEAD of a clean worktree and runs `script/lint-check` and
`script/type-check` on it. Git hands the hook only the first ref of a push, so the shared agent hook adds what the
gate cannot see. It reads the git commands a shell call actually runs, including those inside `bash -c`, `$(…)` and
subshells, and blocks `--no-verify` and `core.hooksPath`, pushes of several refs, tags or deletions, and pushes from a
repository whose `.pre-commit-config.yaml` does not install the hook. Commit messages, here-documents and searches
that merely mention such a push pass. A person who needs any of that pushes with `--no-verify` deliberately. After pulling this change, run `prek install` once (`script/setup/bootstrap` does
it) so the hook exists in your clone.

### Work reaches `main` through a pull request

The `main` ruleset takes every change through a pull request, squash-merged by default — what it requires and how to
relax it is in [REPOSITORY_SETUP.md](REPOSITORY_SETUP.md). That suits agent work: a branch's working commits never reach `main`,
each change can be reverted as a whole, and release-please reads exactly one commit per change. Open a pull request as
a draft while an agent still pushes to it; `haci-issue-triage`, or its autonomous run `haci-issues`, walks a
backlog the same way, one branch and pull request per issue.

## Resources

- [GitHub Copilot Best Practices](https://docs.github.com/en/copilot/tutorials/coding-agent/get-the-best-results)
- [GitHub Copilot hooks reference](https://docs.github.com/en/copilot/reference/hooks-reference)
- [VS Code hooks reference](https://code.visualstudio.com/docs/agents/reference/hooks-reference)
- [Codex hooks](https://learn.chatgpt.com/docs/hooks)
- [OpenCode plugins](https://opencode.ai/v2/docs/build/plugins/server) and
  [permissions](https://opencode.ai/v2/docs/permissions/)
- `AGENTS.md` - Read automatically by Copilot; the single always-loaded instruction file for every agent
- [`.agents/skills/`](../../.agents/skills/README.md) - Task-triggered agent skills. Copilot reads this location
  directly; Claude Code reaches the same files through the `.claude/skills/` symlink
