# Changelog

All notable changes to this project are documented here. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.7] - 2026-12-09

### Fixed
- A local destination written with `~` (e.g. `repository = "~/nas/mac"`) was passed to restic as is. restic does not expand `~`, so it created a folder literally named `~` in the current directory and saved there — on the internal disk, not the NAS. The marker and folder checks expanded `~`, so no error was shown. `~` is now expanded for `local` destinations (also `local:~/…`).

### Changed
- Tested on Ubuntu Server 26.04 (relic 0.1.6, restic 0.18.1): save to a NAS (TrueNAS over NFS) and Cloudflare R2, `relic check`, restore, and a run from the systemd user timer. Also tested the NAS destination from macOS, including the stop when the marker is missing.
- Guide: NFS mount on macOS, TrueNAS Mapall for mixed UIDs, and NAS test results. README lists the tested environments.

## [0.1.6] - 2026-12-08

### Fixed
- `relic save --dry-run` printed a snapshot ID (`完了 snapshot=…`), which looked like a real save. restic reports an ID even in dry-run mode; nothing was stored. The log now says `確認だけ（保存しない）` and shows only the counts, and a dry run no longer overwrites the last-run record shown in the Web UI.

### Changed
- README: note that a tagged install is not moved by `uv tool upgrade`; reinstall with the new tag and `--force`.
- CI: pushes to `main` run only the Ubuntu job. The macOS job runs on pull requests and manual runs, with `continue-on-error`, because GitHub's hosted macOS runners were often queued until the job was cancelled.

## [0.1.5] - 2026-12-08

### Added
- Cloudflare R2 setup guide (`docs/ja/cloudflare-r2.md`, `docs/en/cloudflare-r2.md`): bucket, token permissions, keys, configuration, test and troubleshooting.
- Secret scan warnings show the kind of each match (e.g. `GitHub 1、AWS アクセスキー ID 1`), in the log and the Web UI. Values are still never shown.

### Changed
- Secret scan ignores well-known example and test keys (`AKIAIOSFODNN7EXAMPLE`, `AKIAABCDEFGHIJKLMNOP`, repeated characters, `ABC…`/`012…` sequences, values containing EXAMPLE / DUMMY / FAKE / YOUR …). Such values are still redacted when they appear in redacted files.
- Cloudflare R2 is now marked as tested: save, `relic check` and restore succeeded on macOS (2026-12-08).

## [0.1.4] - 2026-12-07

### Fixed
- Referenced scripts: the Codex notify target inside an app bundle (an 11.6 MB binary) was saved as a hook. Only text scripts (shebang or script extension, up to 1 MB) are included now; app bundles (`.app`), system / package-manager paths, binaries and data files are skipped.
- Referenced scripts: symlinks are followed. A link into an app (e.g. iTerm2's `cc-status`) is skipped; a link to your own script saves the real file instead of the link.
- `relic scan` / Web / TUI: a kind with no files found shows `-` instead of `0 B` (e.g. Crush history), so it is distinguishable from an empty file that exists.

### Changed
- CI no longer runs on tag pushes. The tagged commit is already tested on `main`, and the duplicate macOS job could wait several minutes for a GitHub runner.

## [0.1.3] - 2026-12-07

### Added
- Project AI files: `[projects] roots` / `max_depth`. Finds Git repositories under the roots and saves AI files that Git does not track (`CLAUDE.local.md`, `.claude/settings.local.json`, gitignored `.mcp.json`, `.cursor/`, `.kiro/`, `.serena/`, …). Files that often contain keys are redacted. Shown as the tool `projects`; `relic restore projects` restores the roots.
- Scripts referenced by Claude Code's statusLine / hooks and Codex's notify are included automatically (kind: hooks).
- Installed tools inventory (`inventory.txt`: brew, npm, pnpm, bun, uv, pipx, cargo, apt, snap, VS Code / Cursor extensions, Ollama models). `[inventory] enabled`, `relic restore inventory`.
- Web UI and TUI settings for project roots, depth and the inventory. `relic scan` shows both settings.
- Guide: section 10.

## [0.1.2] - 2026-12-07

### Added
- Kinds of content per tool: instructions, skills, agents & commands, hooks & scripts, plugins & extensions, other settings, settings with keys (redacted), history. Leave kinds out with `skip = [...]` in `[tools.<name>]`, the Web UI ("中身を選ぶ") or the TUI (lower table).
- Extra paths: `[[extra]]` entries (`name`, `path`, `exclude`, `redact`, `enabled`) for files, folders or wildcards that no tool profile covers. Credential exclusion and the secret scan apply. Editable in the Web UI and in a new TUI tab. `relic restore <name>` works for them.
- `relic scan -v` shows size per path and per kind, and which kinds are left out.
- Guide: section 9 (choosing content and extra paths).

### Changed
- Tool profiles use the new kinds instead of `config`. A user profile with the old `config` key is still read (as `settings`).
- Exclude patterns without `/` match a name anywhere under the tool's paths (as in restic), and are also applied to sizes in `relic scan`.

## [0.1.1] - 2026-12-07

### Fixed
- `relic scan`: columns are aligned by display width, so names with full-width characters no longer shift the table; long names are cut with `…`.
- `relic scan` / Web / TUI: the "伏せて保存" column shows size as well as count (`1 件 / 2.3 KB`). Tools that only have redacted files (Claude Desktop, Crush) no longer look empty.
- `relic save --dry-run` works without any destination and lists each redacted file with the number of masked values.
- Claude Code: plugin catalog/directory caches (`~/.claude/plugins/*cache*.json`) are excluded. Glob patterns in `exclude` now also filter `relic scan`.
- CodeRouter: provider files (`*.yaml`, `*.yml`, `*.toml`) were saved as plain config; they are now saved redacted.
- Grok: `config.toml` is saved redacted.
- Redaction keeps values that are only an environment variable name (`api_key_env: NVIDIA_API_KEY`) and `os.environ/...` references.
- README: cloud keys need delete permission because `relic save` prunes old snapshots; the previous advice to remove it would make saves fail.

### Added
- Backup guide in `docs/ja/guide.md` and `docs/en/guide.md`: destinations (USB HDD, NAS via NFS/SMB/SFTP/rest-server, S3, S3-compatible, Cloudflare R2, Backblaze B2), passwords and keys, scheduling, retention, check, restore and troubleshooting.
- Secret value patterns for NVIDIA (`nvapi-`) and Groq (`gsk_`) keys.

### Changed
- Paths verified on macOS: Cline, CodeRouter, Crush, Cursor, Kimi, LM Studio, Qwen Code.

## [0.1.0] - 2026-12-07

### Added
- `relic` command: `scan`, `save`, `check`, `restore`, `snapshots`, `init`, `schedule`, `ui`, `tui`, `--version`.
- Tool profiles for 16 AI coding tools. Paths verified: Claude Code, Claude Desktop, Codex CLI, Grok, Gemini CLI, opencode, claude-code-router, Aider, Ollama. Paths not yet verified: Qwen Code, Kimi, Crush, Cursor, Cline, CodeRouter, LM Studio. User overrides in `~/.config/relic/profiles/`.
- Per-tool selection of settings and history.
- Credential files (`.credentials.json`, `auth.json`, OAuth tokens, …) are always excluded.
- Redacted copies of config files that mix in API keys (`~/.claude.json`, Grok `user-settings.json`, CCR `config.json`, …). Numbers and `$ENV` / `op://` references are kept.
- Secret scan of the files to be saved; reports file names and counts only, never values.
- Multiple restic destinations: local folder / NAS / external disk, S3-compatible (Cloudflare R2, …), Backblaze B2, SFTP, REST server.
- Password and key references: `op://` (1Password CLI), `file:`, `env:`.
- Marker file guard that stops a save when a NAS is not mounted.
- `check`: `restic check` plus a random restore-and-compare test.
- `restore` into a separate, empty folder only.
- Web settings UI (127.0.0.1 only, per-launch token, Host check, CSP) and a terminal UI (textual, optional `[tui]` extra).
- Scheduled runs: systemd user timer on Linux, launchd on macOS.
- Tests (pytest; real backup/restore when restic is installed) and CI on Ubuntu and macOS.

[Unreleased]: https://github.com/zephel01/relic-backup/compare/v0.1.7...HEAD
[0.1.7]: https://github.com/zephel01/relic-backup/compare/v0.1.6...v0.1.7
[0.1.6]: https://github.com/zephel01/relic-backup/compare/v0.1.5...v0.1.6
[0.1.5]: https://github.com/zephel01/relic-backup/compare/v0.1.4...v0.1.5
[0.1.4]: https://github.com/zephel01/relic-backup/compare/v0.1.3...v0.1.4
[0.1.3]: https://github.com/zephel01/relic-backup/compare/v0.1.2...v0.1.3
[0.1.2]: https://github.com/zephel01/relic-backup/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/zephel01/relic-backup/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/zephel01/relic-backup/releases/tag/v0.1.0
