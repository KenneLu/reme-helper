# reme-helper

**English** | [简体中文](README.zh-CN.md)

Set up ReMe, connect your agents to it, and keep one memory across machines.

**A Windows tray application for [ReMe](https://github.com/agentscope-ai/ReMe).** It writes ReMe's
configuration from a window instead of by hand, runs the service, and connects agent clients — Codex and
Claude Code on Windows, Codex and Claude Code inside a VM, and DeepSeek Harness — to a single ReMe
instance with a single workspace.

## Features

### Configuration

ReMe's behaviour comes from YAML: which jobs run, on what schedule, against which model and embedding
endpoint. The app writes that configuration from a window, and validates it before saving — a change that
fails is rolled back.

- **Modes** — Basic, Full, or Custom. The mode is derived from the generated file's content, so it cannot
  disagree with what is actually running.
- **Job allowlist** — writes `service.jobs`, checked against the jobs that exist in your ReMe version (a name
  that does not exist makes ReMe fail at startup).
- **LLM and embedding** — endpoints, models, keys, token budget, reasoning effort, embedding dimensions, and
  the consolidation schedule. Keys go to `.env`, everything else to the generated config.
- **Connection tests** — a real request that verifies the model returns structured JSON (which `auto_memory`
  and `auto_dream` require), and an embedding test that checks similar sentences score above unrelated ones.

### Running it

Start, stop and restart the ReMe service, and see whether it is healthy, from the tray.

### VM tunnels

Named SSH reverse-tunnel targets powered by Windows OpenSSH (`template.tunnel_kit` + `template.tunnel_ui`),
each with its own VM-side port so a VM reaches the same ReMe instance. Supports one-click host discovery and
import from `~/.ssh/config` (with parallel passwordless reachability checks), `~/.ssh` / OpenSSH Agent key
scanning, inline connect/disconnect in Settings, probe-first auto-adoption, and backoff auto-reconnect.
Choose a status refresh interval from 20 seconds to one hour in the tray (five minutes by default).
Connect/disconnect transitions generate notifications, and the native-resolution yellow status badge means at
least one tunnel is online.

## What it connects

| Client | How it reaches ReMe |
|---|---|
| Codex (Windows) | MCP server entry + a lifecycle hook that records conversations automatically |
| Claude Code (Windows) | MCP entry + skill; recording via the official Stop hook (one async patch needed on Windows) or the same capture script |
| Codex (inside a VM) | the same script as Windows, through the reverse tunnel, pointed at the tunnel port |
| Claude Code (inside a VM) | the official path cannot read a remote transcript, so a capture script reads it locally and submits the delta |
| DeepSeek Harness | ReMe's official DSH plugin, plus an MCP client entry for write access |

The app ships the step-by-step guide for all of them, both capture scripts included: read it in a window, or
copy it and hand the whole thing to an agent that can edit files on the machine. That agent **probes which
clients are installed and whether a second machine exists first**, reports which ends apply, and only then
wires up and verifies each one you confirm.

## Install

1. Download `reme-helper-<version>-windows-x64.zip` from [Releases](../../releases) and unpack it anywhere.
2. Run `reme-helper.exe`. It lives in the tray; double-click the icon for the settings window.
3. If ReMe is not detected, click **Copy install prompt** and give it to an agent, then point the app at the
   ReMe folder — or click **Scan** to find it.
4. Fill in the LLM and embedding endpoints, click **Test**, then **Validate and save**.
5. For agent clients, click **Read the setup guide** (or **Copy the setup guide**) and follow it.

To update later, use **Check for ReMe Helper updates** in the tray menu. It replaces the app in place and
keeps the previous build in `%LOCALAPPDATA%\reme-helper\_backup`.
The app also checks in the background on every startup and only notifies when a newer release exists; it
never installs one automatically.

> [!IMPORTANT]
> ReMe must be running for agents to use memory. The app manages that, but it does not install ReMe itself —
> that is what the install prompt and **Scan** are for.

## Modes

| Mode | Config file | What is on |
|---|---|---|
| Basic | `config/app.yaml` | Markdown read/write, BM25, wikilinks, Studio, MCP, index maintenance. No model calls. |
| Full | `config/app-full.yaml` | ReMe's official defaults: Auto Memory, Auto Resource, Auto Dream, internal Chat. Needs LLM credentials. |
| Custom | `config/app-custom.yaml` | You pick: auto memory, Claude Code entry, resource processing, dream, proactive, chat, embedding, FAISS, Studio, MCP. |

Switching modes swaps the capability set only — addresses, models, keys, and tuning values are shared settings
and are never cleared. Editing one capability while on a preset switches you to Custom and applies just that
change.

## Skills

Skills are read from one location. Installing a skill into `~/.agents/skills/<name>/` makes it available to
Codex, DeepSeek Harness, and other agents that follow the same conventions — do not also copy it into
`~/.codex/skills/`, which would load the same skill twice:

```text
~/.agents/skills/<name>/SKILL.md      canonical user-scope location
```

The app itself is not a skill and needs no installation beyond unpacking the zip.

## Configuration and data

Everything the app writes lives in `%LOCALAPPDATA%\reme-helper\`, never in the folder you unpacked:

```text
config.json    settings written by the window (API keys stay in ReMe's .env)
logs/          the app's own log, rotated at 1 MB with 3 backups
_backup/       the previous build, kept by an in-place update
```

Field-by-field reference: [docs/en/configuration.md](docs/en/configuration.md). Memory data stays in ReMe's
workspace — deleting reme-helper never deletes memories. Quitting stops the ReMe process and the SSH tunnels
it started.

## Troubleshooting

- **The process is running but its tray icon has not appeared yet:** Windows Explorer can delay removing a stale icon. The helper retries in the background for about five minutes; if the first three retries fail, it also shows an explanatory dialog. Search for `tray: registration` in `%LOCALAPPDATA%\reme-helper\logs\reme-helper.log`.
- **Quit without the tray UI:** run `reme-helper.exe --quit`. It uses the same cleanup path as **Quit** in the tray menu.
- **The quit confirmation cannot be shown at all** (damaged package: the Tcl/Tk runtime is gone, so no dialog can be created): the helper logs one line and exits anyway while leaving the ReMe service and SSH tunnels untouched. Cancelling in either dialog still keeps the app running.
- **Roll back an update:** the previous build is in `%LOCALAPPDATA%\reme-helper\_backup`; quit the current instance before restoring it.

## Development

```bat
build.bat          :: tests, icon, package, verify - then start the new exe
build.bat release  :: the same, plus the packaged --release check
build.bat norun    :: build without launching it
release.bat        :: tag v<version> and push; CI publishes the zip
```

`src/` holds the application, `tests/` the test suites (all `tests/test_*.py` run automatically before packaging),
`scripts/` the build and the release-config generator, and `docs/` the documentation the app reads at runtime.
The version lives in `src/main.py` (`VERSION`, currently `1.2.32`) — the single source of truth for the app,
the release folder name, and the git tag; pushing a `v*` tag triggers CI to publish a release. See
[CHANGELOG.md](CHANGELOG.md) for version history.

**Shared template and ReMe compatibility.** `src/template/` is a git submodule pinned to the shared
helper template (`paths`, `config_kit`, `log_kit`, `tray_kit`, `i18n`, `autostart`, `update_helper`, `update_ui`,
`temp_kit`, `tray_icons`, `tunnel_kit`); a fresh clone requires `git clone --recurse-submodules`.
Tool-specific parameters live in `src/app_params.py` (including `SUPPORTED_REME_VERSION`, currently **0.4.2.3**,
covering the 45-job table, `codex_app_server` component, `agent_wrapper.codex` options, and `agentscope` pin).
Local builds guard against overwriting the directory of a currently running instance; building a different
version directory is permitted, and `release/` is a local artifact not committed to git.

## License

[MIT](LICENSE) © 2026 KenneLu
