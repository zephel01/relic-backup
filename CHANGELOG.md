# Changelog

All notable changes to this project are documented here. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Backup guide in `docs/ja/guide.md` and `docs/en/guide.md`: destination setup (USB HDD, NAS via NFS/SMB/SFTP/rest-server, S3, S3-compatible, Cloudflare R2, Backblaze B2), passwords and keys, scheduling, retention, check, restore and troubleshooting.

### Fixed
- README: cloud keys need delete permission because `relic save` prunes old snapshots; the previous advice to remove it would make saves fail.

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

[Unreleased]: https://github.com/zephel01/relic-backup/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/zephel01/relic-backup/releases/tag/v0.1.0
