# Working without the dev container

The dev container is the quickest way in, not a requirement. The same scripts run on your own machine and in the
cloud sessions of coding agents, with the same tool versions, because `mise.toml` pins them for every environment.

## Windows

Work inside WSL2 or the dev container. The scripts and Home Assistant need Linux or macOS, so a native Windows checkout
is not supported: the scripts under `script/` stop there, and an agent session reports it where Git Bash is installed.
Clone inside the WSL2 distribution rather than opening a folder on the Windows drive.

In Claude Desktop, choose the distribution under **WSL** in the environment selector of the Code tab; it does not install
WSL or switch to it on its own. It needs WSL 2 with `git` in the distribution. Anthropic lists
[plugins as unavailable in WSL sessions](https://code.claude.com/docs/en/desktop-wsl), which can leave the `haci-*`
skills out; VS Code with the dev container and the Claude Code CLI in WSL2 do not have that limit.

The repository contains symlinks. A checkout made by Git for Windows with `core.symlinks=false` holds small text files
instead, while `git status` stays clean. Developer Mode only permits links; Git needs `core.symlinks` as well, which its
installer leaves off unless it could create links at install time. Turn on Windows Developer Mode, then:

```bash
git config core.symlinks true
```

Look at `.claude/skills`, `.claude/rules/instructions` and `.github/instructions`. A placeholder holds one path and
nothing else. Delete each placeholder and restore it with `git checkout -- <path>`; leave a file that holds your own
content.

## On your own machine

**You need** git, bash 4.4 or newer, Node.js (any current LTS) and [mise](https://mise.jdx.dev/getting-started.html). macOS
ships bash 3.2, so install a newer one with `brew install bash`. Without mise the scripts use the tools on your `PATH`:
install [uv](https://docs.astral.sh/uv/) (`bootstrap` stops without it) and the other tools in `mise.toml` yourself.
They work as long as their versions happen to fit.

```bash
script/setup/bootstrap   # mise's tools, a venv with Home Assistant and the test dependencies, the git hooks
script/develop           # Home Assistant at http://localhost:8123, or on the next free port
```

`bootstrap` takes several minutes the first time; running it again only updates what changed. The environments live in
`.local/ha-venv-host` in the checkout; `.local/ha-venv` links there and is itself linked as `.venv`, and `mise.toml`
names it, so every script — and any shell that runs `mise env` — gets its Python ahead of mise's own. Activating mise in
your shell (`mise activate`) is optional: the scripts apply it themselves. The dev container points `.local/ha-venv` at
its own volume instead, so opening the checkout there and coming back rebuilds nothing.

`.local/ha-venv` always is the active Home Assistant environment: by default the minimum version from `hacs.json`.
`script/ha-env` adds and switches to the newest stable or beta release next to it —
[Testing against a newer Home Assistant](CUSTOMIZATION.md#testing-against-a-newer-home-assistant).

**Tools of your own** go in `mise.local.toml`, which git ignores. Tools the integration itself needs go in
`.config/mise/conf.d/project.toml`, which the template sync leaves alone; `mise.toml` belongs to the blueprint.

### What only the dev container has

| In the dev container                                                                    | On your own machine                                                                                                          |
| --------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| Terminal tools from `mise.devcontainer.toml` (`bat`, `fzf`, `just`, …)                  | Install them yourself, or load the file with `MISE_ENV=devcontainer`                                                         |
| System libraries some Home Assistant wheels build against (`libturbojpeg`, `ffmpeg`, …) | Your package manager, when an install asks for one                                                                           |
| The agent CLIs (Claude Code, Codex, OpenCode, Copilot)                                  | Install the ones you use                                                                                                     |
| Managed agent settings in `/etc` (`bypassPermissions` for Claude Code)                  | The committed `.claude/settings.json` and `opencode.json` protect the same paths, with the agent asking before other actions |

### Several instances on one host

Each checkout, every worktree included, can run its own Home Assistant at the same time, with its own `config/`.
`script/develop` stops only the instance of its own checkout. A dev container runs beside them when it is opened on
another checkout; on the same folder it shares that `config/`, so run only one of the two there.

- **HTTP:** 8123 when nothing answers there, otherwise the next free port from 8124 on. The start banner names it,
  `.local/ha-develop.json` records it, and `script/ha` reads it from there. `HA_PORT=8200 script/develop` asks for
  exactly one port and fails when it is taken.
- **debugpy:** 5678 or the next free one, `HA_DEBUGPY_PORT` for exactly one. VS Code's attach configuration stays on 5678. This needs `port: !env_var HA_DEBUGPY_PORT 5678` under `debugpy:` in `config/configuration.yaml`; the template
  sync does not touch `config/`, so an existing repository adds it by hand.
- **The dev container** keeps 8123, the port it forwards, and fails when something inside it holds that one.
- **A port you set** under Settings > System > Network is used as it is, and a taken one ends the start. A port set to
  8123 there counts as the default.

Home Assistant reads its port only from `config/.storage/http`, so `script/develop` writes it there before the start
and notes in `config/.storage/dev_http_port` what it wrote. Two starts in the same few seconds can still choose the
same port; the second then fails to bind it.

## With a coding agent

When a session starts, `.agents/hooks/session-start.sh` prepares the checkout — Claude Code and Copilot run it through
`.claude/settings.json`, Codex through `.codex/hooks.json`, OpenCode through its plugin. Long work runs in the
background and reports in `.local/<script>.status` and `.local/<script>.log`.

- **On your machine** a checkout without a venv, such as each new worktree an agent opens, runs
  `script/setup/bootstrap` in the background when mise or uv is installed, and the agent tells you it runs. Each worktree gets its own Home
  Assistant venv, so its first session costs disk space and a few minutes. A checkout that is set up gets its pinned
  tools checked and its agent plugins updated in the background after a pull that moved their pin or a new release
  under their major tag. A failed bootstrap is reported, not retried. It never installs mise there.
- **In a Claude Code cloud session** it first installs the agent plugins, which takes seconds, then runs
  `script/setup/bootstrap` in the background. Nothing has to be configured in the cloud environment; wait for
  `.local/bootstrap.status` to read `done` before running tests.
- **In Codex cloud**, the environment's setup script is `script/setup/codex-cloud`, which `AGENTS.md` names.
- **For the Copilot coding agent on GitHub**, `.github/workflows/copilot-setup-steps.yml` runs `script/setup/bootstrap`
  before it starts. Whether that agent loads the haci plugins has not been checked; bootstrap installs none under
  GitHub Actions.

The Claude desktop app can open Home Assistant in its browser pane (`.claude/launch.json` starts `script/develop`).
Cloud sessions have no such preview; there, `script/ha` is how an agent looks at the running instance.

## Keeping it current

After a pull that changed `mise.toml` or the requirements, run `script/setup/bootstrap` again. Agents' sessions check
the tools on their own; the venv is only rebuilt when Home Assistant's version changes.
