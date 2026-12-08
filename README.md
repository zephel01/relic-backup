<p align="center">
  <img src="docs/assets/banner.svg" alt="relic-backup — Back up the settings and history of AI coding tools" width="100%">
</p>

<p align="center">
  <a href="https://github.com/zephel01/relic-backup/actions/workflows/ci.yml"><img src="https://github.com/zephel01/relic-backup/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/zephel01/relic-backup/releases"><img src="https://img.shields.io/github/v/release/zephel01/relic-backup?include_prereleases&sort=semver&color=fbbf24" alt="Release"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/backend-restic-22d3ee" alt="restic">
  <img src="https://img.shields.io/badge/secrets-redacted-a78bfa" alt="Secrets redacted">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-fbbf24" alt="MIT License"></a>
</p>

<p align="center">
  <b>English</b> · <a href="README.ja.md">日本語</a>
</p>

---

**relic-backup** backs up the **settings and conversation history** of AI coding tools — Claude Code, Codex, Grok, Gemini CLI and more — into encrypted [restic](https://restic.net/) repositories. The command is `relic`.

When a dev machine's disk dies, your code is still on GitHub, but your agent instructions (`CLAUDE.md`, skills), MCP and router settings, and session history lived only in your home directory. relic picks up exactly those and keeps them on a NAS, an external disk, or the cloud.

> [!IMPORTANT]
> If you lose the restic password, the backup cannot be restored. Keep it in a password manager and keep the emergency kit on paper.

## Contents

- [Highlights](#highlights)
- [How it works](#how-it-works)
- [Install](#install)
- [Quick start](#quick-start)
- [Screenshots](#screenshots)
- [Supported tools](#supported-tools)
- [Configuration](#configuration)
- [Notes](#notes)
- [Documentation](#documentation)
- [Development](#development)
- [License](#license)

## Highlights

- **Finds installed tools** — choose settings and history for each tool, and switch off individual kinds of content (instructions, skills, agents, hooks, plugins, other settings, keyed settings, history).
- **Project AI files** — collects files that Git does not track (`CLAUDE.local.md`, `.claude/settings.local.json`, a gitignored `.mcp.json`, …) from repositories under folders you choose.
- **Referenced scripts and inventory** — scripts called by Claude Code's statusLine / hooks and Codex's notify are included automatically; a list of tools installed with brew, npm, uv, … is saved too.
- **Extra paths** — add files or folders that no tool profile covers (your own scripts, tools without a profile), with exclude patterns.
- **Never stores credentials** — `.credentials.json`, `auth.json`, OAuth tokens and the like are always excluded, whatever you select.
- **Redacts keys** — config files that mix in API keys (`~/.claude.json`, Grok's `user-settings.json`, …) are saved as copies with keys replaced by `***REDACTED-BY-RELIC***`. Numbers such as `max_tokens` and `$ENV` / `op://` references are kept.
- **Warns about leftovers** — if a file to be saved still looks like it contains an API key, relic reports the file name and count only (never the value).
- **Several destinations** — local folder / NAS / external disk, S3-compatible (Cloudflare R2, …), Backblaze B2, SFTP. The same snapshot goes to all of them.
- **Secrets by reference** — `op://` (1Password CLI), `file:`, `env:`. No passwords in the config file.
- **Stops when the target is missing** — a marker file prevents silently writing to the local disk when the NAS failed to mount.
- **Restores elsewhere** — restores go into a separate empty folder; originals are never overwritten.
- **Two settings UIs** — Web (listens on 127.0.0.1 only, per-launch token) and terminal (TUI). Both edit the same config file.
- **Scheduled runs** — systemd user timer on Linux, launchd on macOS.
- **Few dependencies** — Python standard library and restic. [textual](https://github.com/Textualize/textual) only for the TUI.

## How it works

```mermaid
flowchart LR
    A["~/.claude, ~/.codex, ~/.grok, …"] -->|"relic scan"| B{"Select tools<br/>settings / history"}
    B -->|"relic save"| C["Staging<br/>credentials excluded<br/>keys redacted<br/>secret scan"]
    C -->|"restic backup"| D["NAS / local"]
    C -->|"restic backup"| E["S3 / R2 / B2 / SFTP"]
    D -->|"relic check"| F["Integrity + random<br/>restore test"]
    E -->|"relic restore"| G["Separate folder"]
```

## Install

```bash
# restic (required)
sudo apt install restic        # Ubuntu
brew install restic            # macOS

# relic (add [tui] for the terminal UI)
uv tool install "relic-backup[tui] @ git+https://github.com/zephel01/relic-backup@v0.1.7"
# or: pipx install "relic-backup[tui] @ git+https://github.com/zephel01/relic-backup@v0.1.7"

relic --version
```

When installed with a tag, `uv tool upgrade` keeps that tag. To move to a new release, run the same command with the new tag and `uv tool install --force`.

## Quick start

```bash
relic scan -v          # installed tools, target paths and sizes
relic ui               # Web settings UI (opens a browser)
relic tui              # terminal settings UI
relic init             # create the restic repositories
relic save             # back up (--dry-run lists the targets only)
relic check            # integrity check + restore test of random files
relic snapshots        # list snapshots
relic restore codex --target ~/restore-codex   # restore one tool into a separate folder
relic schedule install # register the scheduled run (also done when you save "run daily" in the UI)
```

First setup (example: NAS + Cloudflare R2):

1. Run `relic ui` and add a folder/NAS destination (`＋ フォルダ・NAS・外付け HDD`) and an S3-compatible one (`＋ S3 互換（R2 など）`). The UI is in Japanese for now.
2. Write passwords as 1Password references such as `op://Private/relic-backup/password` (or `file:~/.config/relic/password`).
3. Create the marker on the NAS: `touch /mnt/nas-backup/.relic-target`
4. Save settings (`設定を保存`) → initialize each destination (`初期化`) → back up now (`今すぐ保存`).

## Screenshots

<p align="center">
  <img src="docs/img/web-tools.png" alt="Web UI: tools" width="100%">
</p>

<p align="center">
  <img src="docs/img/web-destinations.png" alt="Web UI: destinations" width="49%">
  <img src="docs/img/tui-tools.png" alt="Terminal UI" width="49%">
</p>

## Supported tools

| Tool | Settings | History | Notes |
|---|---|---|---|
| Claude Code | settings.json, CLAUDE.md, agents, commands, skills, hooks | projects (sessions), history.jsonl | `~/.claude.json` saved redacted |
| Claude Desktop | MCP config | — | Conversations live on the server |
| Codex CLI | config.toml, AGENTS.md, prompts, skills | sessions, history.jsonl | Honors `CODEX_HOME` |
| Grok (Grok Build / grok-cli) | settings, skills, plugins | sessions | Honors `GROK_HOME`; user-settings.json and config.toml redacted |
| Gemini CLI | GEMINI.md, commands, extensions | tmp (chats) | settings.json redacted |
| opencode | opencode.json, agent, command, plugin | opencode.db, storage | |
| claude-code-router (CCR) | plugins | — | config.json redacted |
| Aider | model settings | — | `.aider.conf.yml` redacted; history lives in each project |
| Ollama | — | CLI input history | Models are not included |
| CodeRouter | plugins | — | All `~/.coderouter/*.{yaml,yml,toml,json}` redacted |
| Qwen Code, Kimi, Crush, Cursor, Cline, LM Studio | per profile | per profile | Paths verified on macOS. Check with `relic scan -v` and override if needed |

Profiles live in `src/relic_backup/profiles/*.toml`. A TOML file with the same name in `~/.config/relic/profiles/` overrides it.

## Configuration

`~/.config/relic/config.toml` (editing by hand is fine):

```toml
[schedule]
enabled = true
time = "03:45"

[tools.claude-code]
enabled = true
config = true
history = true
skip = ["plugins"]          # kinds of content to leave out (optional)

[projects]                  # where to look for untracked AI files (optional)
roots = ["~/works"]

[[extra]]                   # extra paths (optional)
name = "scripts"
path = "~/scripts"
exclude = ["node_modules", "*.log"]
enabled = true

[[destinations]]
name = "nas"
type = "local"
repository = "/mnt/nas-backup/relic"
password = "op://Private/relic-backup/password"
marker = "/mnt/nas-backup/.relic-target"
enabled = true

[[destinations]]
name = "r2"
type = "s3"
repository = "s3:https://<account>.r2.cloudflarestorage.com/<bucket>/relic"
password = "op://Private/relic-backup/password"
env = { AWS_ACCESS_KEY_ID = "op://Private/R2 relic/access-key-id", AWS_SECRET_ACCESS_KEY = "op://Private/R2 relic/secret-access-key" }
enabled = true
```

The Web UI listens on 127.0.0.1 only. To use it on a server, tunnel over SSH — or just run `relic tui` in the SSH session:

```bash
ssh -L 8765:127.0.0.1:8765 <server>   # on your machine
relic ui --no-browser                  # on the server; open the printed URL locally
```

## Notes

- **Tested on** macOS (Apple Silicon) and Ubuntu Server 26.04, with a NAS (TrueNAS over NFS) and Cloudflare R2 as destinations: save, `relic check`, restore and scheduled runs (launchd / systemd) (2026-12-08 to 12-09).
- **Scheduled runs cannot sign in to 1Password.** For destinations used by the schedule, pass the password via `file:` (mode 600) or a 1Password service account.
- **Scope cloud keys to one bucket.** Delete permission is required, because relic prunes old snapshots after every save. For backups a compromised machine cannot delete, use storage-side protection (NAS snapshots, S3 versioning, R2 bucket locks).
- **Redacted copies have no keys.** After restoring, put the keys back.
- History contains your conversations verbatim. Keep destinations readable only by you (restic repositories are encrypted).

## Documentation

| | English | 日本語 |
|---|---|---|
| Backup guide (destinations, keys, scheduling, restore, troubleshooting) | [guide.md](docs/en/guide.md) | [guide.md](docs/ja/guide.md) |
| Cloudflare R2 as a destination (bucket, token, test results) | [cloudflare-r2.md](docs/en/cloudflare-r2.md) | [cloudflare-r2.md](docs/ja/cloudflare-r2.md) |

## Development

```bash
pip install pytest ruff "textual>=0.80"
ruff check src tests
pytest -q          # with restic installed, this runs a real backup and restore
```

Changes: [CHANGELOG.md](CHANGELOG.md)

## License

[MIT](LICENSE)
