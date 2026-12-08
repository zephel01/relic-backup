# Backup guide

How to keep the settings and history of your AI coding tools safe with relic-backup: destinations, passwords and keys, daily operation, and restoring.

- Applies to: v0.1.7
- Command list: [README](../../README.md#quick-start)

> [!NOTE]
> The Web UI and log messages are in Japanese for now. Messages quoted in [Troubleshooting](#8-troubleshooting) are shown with an English gloss.

## Contents

1. [Example layouts (3-2-1)](#1-example-layouts-3-2-1)
2. [Destinations](#2-destinations)
3. [Passwords and keys](#3-passwords-and-keys)
4. [First backup](#4-first-backup)
5. [Scheduling and retention](#5-scheduling-and-retention)
6. [Verifying (check)](#6-verifying-check)
7. [Restoring](#7-restoring)
8. [Troubleshooting](#8-troubleshooting)
9. [Choosing content and extra paths](#9-choosing-content-and-extra-paths)
10. [Project AI files, referenced scripts and inventory](#10-project-ai-files-referenced-scripts-and-inventory)

---

## 1. Example layouts (3-2-1)

Three copies, two kinds of media, one off-site. relic sends the same snapshot to every enabled destination, so listing destinations is enough.

```mermaid
flowchart LR
    A["Dev machine<br/>~/.claude, ~/.codex …"] -->|"relic save"| B["NAS<br/>(daily)"]
    A -->|"relic save"| C["USB HDD<br/>(when plugged in)"]
    A -->|"relic save"| D["Cloudflare R2<br/>(daily, off-site)"]
```

| Layout | For | Destinations |
|---|---|---|
| Minimal | Getting started | USB HDD or NAS |
| Standard | You have a NAS | NAS + R2 (or S3) |
| 3-2-1 | Losing it would hurt | NAS + USB HDD + R2 |

Decide up front:

- **One repository per machine.** With several machines (e.g. a Mac and a Linux box), use `.../relic/mac` and `.../relic/evox2`. A shared repository works, but `relic restore`'s default `latest` may then point at another machine's snapshot ([section 7](#7-restoring)).
- **Keep the USB HDD unplugged.** Back up on the days you plug it in. On other days its marker file is missing, so only that destination stops; the others continue.
- **Include one cloud destination.** A NAS and a USB HDD at home are lost together in a fire, theft or lightning strike.

## 2. Destinations

Configure destinations in `relic ui` (Destinations tab), `relic tui`, or `[[destinations]]` in `~/.config/relic/config.toml`.

### Common keys

| Key | Required | Meaning |
|---|---|---|
| `name` | yes | Destination name, used with `--dest` |
| `type` | yes | `local` / `sftp` / `s3` / `b2` / `rest` |
| `repository` | yes | restic repository location. Local destinations may use `~` (v0.1.7 and later; write an absolute path on v0.1.6 and earlier) |
| `password` | yes | Reference to the repository password: `op://` / `file:` / `env:` ([section 3](#3-passwords-and-keys)) |
| `env` | | Environment variables for restic (cloud keys, …). Values may be references or plain strings |
| `marker` | | Marker file. If it is missing, this destination is skipped |
| `enabled` | | `false` excludes it from `relic save` (still usable with `--dest <name>`) |

### Which type

| Destination | `type` | Marker | Notes |
|---|---|---|---|
| USB HDD | `local` | required | Path to the mount point |
| NAS (NFS / SMB mount) | `local` | required | Simplest; the OS handles mounting |
| NAS (SSH) | `sftp` | not needed | No mount; key-based login required |
| NAS (rest-server) | `rest` | not needed | Can run append-only |
| AWS S3 | `s3` | not needed | |
| S3-compatible (MinIO, Wasabi, …) | `s3` | not needed | Endpoint in the URL |
| Cloudflare R2 | `s3` | not needed | Used as S3-compatible |
| Backblaze B2 | `s3` recommended | not needed | restic recommends B2's S3-compatible API |

### USB HDD

```toml
[[destinations]]
name = "usb"
type = "local"
repository = "/Volumes/BackupHDD/relic/mac"     # macOS
# repository = "/mnt/usb-backup/relic/evox2"    # Linux
password = "file:~/.config/relic/password"
marker = "/Volumes/BackupHDD/.relic-target"
enabled = true
```

```bash
touch /Volumes/BackupHDD/.relic-target
```

- **Always create the marker.** When the disk is unplugged, `/Volumes/BackupHDD` or `/mnt/usb-backup` can remain as an empty folder. Without a marker relic would write there and fill your internal disk. With one, relic stops that destination with "marker file not found (not mounted?)".
- Put the marker at the **top of the disk**, not inside the repository.
- On a Linux server, mount by UUID in fstab with `nofail` so boot does not hang when the disk is absent:

```text
UUID=xxxx-xxxx  /mnt/usb-backup  ext4  defaults,nofail,x-systemd.device-timeout=10s  0  2
```

### NAS (NFS / SMB mount)

```toml
[[destinations]]
name = "nas"
type = "local"
repository = "/mnt/nas-backup/relic/evox2"
password = "file:~/.config/relic/password"
marker = "/mnt/nas-backup/.relic-target"
enabled = true
```

Linux NFS fstab example (`nofail` and `_netdev` keep boot going when the NAS is down):

```text
nas.lan:/mnt/pool/backup  /mnt/nas-backup  nfs  defaults,_netdev,nofail,x-systemd.device-timeout=10s  0  0
```

Mounting NFS on macOS (if the Mac's UID differs from the owner on the NAS, use Mapall below):

```bash
mkdir -p ~/nas
sudo mount -t nfs -o resvport,rw,nolocks,locallocks nas.lan:/mnt/pool/backup/relic ~/nas
```

On macOS, mounting SMB via Finder's "Connect to Server" gives `/Volumes/<share>`. It may be gone after logging in again, so always use a marker.

On the NAS side:

- **Enable NAS snapshots** (periodic ZFS snapshots on TrueNAS). If the dev machine is compromised and the repository deleted, you can still recover from the NAS.
- Use a dedicated dataset / share for relic, writable only from your dev machines.
- **Permission denied on a TrueNAS NFS share**: NFS compares owners by UID, so a Mac (UID 501) and Linux (UID 1000) cannot both write. Set the relic dataset to the owning user and group with mode 770, and set that user as the share's Mapall user / group. Allow only the IPs of your machines.

Results on the author's setup (TrueNAS over NFS, 2026-12-08 to 12-09):

| Machine | First save | Second save | check / restore | Marker |
|---|---|---|---|---|
| Mac (14 tools) | about 28 s, 25,390 new files | about 22 s, 0 new, 16 changed | identical | stopped when unmounted |
| Ubuntu Server 26.04 (Claude Code only) | about 16 s to both NAS and R2 | about 12 s | identical | — |

### NAS (SFTP)

Writes over SSH without mounting. Requires passwordless key-based login.

```toml
[[destinations]]
name = "nas-sftp"
type = "sftp"
repository = "sftp:backup@nas.lan:/mnt/pool/backup/relic/evox2"
password = "file:~/.config/relic/password"
enabled = true
```

With `Host nas` in `~/.ssh/config`, `sftp:nas:/mnt/pool/backup/relic/evox2` also works. For a non-standard port: `sftp://backup@nas.lan:2222//mnt/pool/backup/relic/evox2` (`//` for an absolute path).

### NAS (rest-server)

Run [rest-server](https://github.com/restic/rest-server) on the NAS. With `--append-only`, the dev machine can only add data. relic removes old snapshots after every save ([section 5](#5-scheduling-and-retention)), so that step fails in append-only mode — see [Troubleshooting](#8-troubleshooting).

```toml
[[destinations]]
name = "nas-rest"
type = "rest"
repository = "rest:https://nas.lan:8000/evox2/"
password = "file:~/.config/relic/password"
env = { RESTIC_REST_USERNAME = "evox2", RESTIC_REST_PASSWORD = "file:~/.config/relic/rest-password" }
enabled = true
```

### AWS S3

```toml
[[destinations]]
name = "s3"
type = "s3"
repository = "s3:s3.ap-northeast-1.amazonaws.com/<bucket>/relic/evox2"
password = "file:~/.config/relic/password"
env = { AWS_ACCESS_KEY_ID = "file:~/.config/relic/aws-id", AWS_SECRET_ACCESS_KEY = "file:~/.config/relic/aws-secret" }
enabled = true
```

- Use the endpoint of the bucket's region. Virtual-hosted style (`<bucket>.s3.amazonaws.com`) is not supported.
- Scope the IAM user to this bucket ([section 3](#cloud-key-permissions)).

### S3-compatible (MinIO, Wasabi, …)

```toml
[[destinations]]
name = "minio"
type = "s3"
repository = "s3:https://minio.lan:9000/<bucket>/relic/evox2"
password = "file:~/.config/relic/password"
env = { AWS_ACCESS_KEY_ID = "file:~/.config/relic/minio-id", AWS_SECRET_ACCESS_KEY = "file:~/.config/relic/minio-secret" }
enabled = true
```

- Format: `s3:https://<endpoint>/<bucket>/<path>`.
- If the service needs a region, add `AWS_DEFAULT_REGION` to `env` (restic defaults to `us-east-1`).
- Backblaze B2 works the same way: `s3:https://s3.<region>.backblazeb2.com/<bucket>/relic/evox2`.

### Cloudflare R2

```toml
[[destinations]]
name = "r2"
type = "s3"
repository = "s3:https://<account_id>.r2.cloudflarestorage.com/<bucket>/relic/evox2"
password = "file:~/.config/relic/password"
env = { AWS_ACCESS_KEY_ID = "file:~/.config/relic/r2-id", AWS_SECRET_ACCESS_KEY = "file:~/.config/relic/r2-secret", AWS_DEFAULT_REGION = "auto" }
enabled = true
```

1. Create an R2 bucket in the Cloudflare dashboard.
2. Create an R2 API token with "Object Read & Write", limited to that bucket.
3. Save the access key ID and secret to `r2-id` / `r2-secret` ([section 3](#3-passwords-and-keys)).
4. `<account_id>` is shown on the R2 page of the dashboard.

> [!NOTE]
> Saving, `relic check` and restoring with R2 were tested on macOS on 2026-12-08. Step-by-step setup and results: [Using Cloudflare R2 as a destination](cloudflare-r2.md).

## 3. Passwords and keys

### References

The config file holds only where to read secrets from, never the values.

| Form | Reads from | Use for |
|---|---|---|
| `op://Vault/Item/field` | 1Password CLI (`op read`) | Manual runs |
| `file:~/.config/relic/password` | A file (surrounding whitespace stripped) | Scheduled runs |
| `env:RELIC_PASSWORD` | An environment variable | CI, or passing from another tool |

`password` must use one of these. Values in `env` may be references or plain strings such as `auto`.

### Use `file:` for scheduled runs

`op://` needs a signed-in 1Password session, which a nightly timer does not have. Use `file:` for destinations used by the schedule:

```bash
mkdir -p ~/.config/relic && chmod 700 ~/.config/relic
op read "op://Private/relic-backup/password" > ~/.config/relic/password   # export from 1Password
chmod 600 ~/.config/relic/password
```

A 1Password service account (`OP_SERVICE_ACCOUNT_TOKEN`) lets `op://` work unattended, but that token must also be stored somewhere, just like a `file:`.

### Losing the password means losing the backup

restic repositories are encrypted. **Without the password, the backup cannot be restored.**

- Keep the password in a password manager and keep its emergency kit on paper.
- When the dev machine's disk dies, `~/.config/relic/password` dies with it. Keep the master copy off the machine.
- Per-destination passwords are fine but add more to keep track of. One password for all is fine since each repository is separate.

### Cloud key permissions

- **Scope keys to one bucket.** No other buckets, no admin rights.
- **Delete permission is required.** relic runs `restic forget --prune` after every save; without delete permission the end of the save fails.
- If you want backups that cannot be deleted by a compromised machine, protect them on the storage side instead of removing permissions: ZFS snapshots on a NAS, versioning and lifecycle rules on S3, bucket locks on R2.

### What is never saved

Regardless of your selection:

- Credential files (`~/.claude/.credentials.json`, `~/.codex/auth.json`, …) → log in again in each tool after restoring.
- API keys inside config files → saved as `***REDACTED-BY-RELIC***`. Put the keys back after restoring.

If a file to be saved still looks like it contains an API key, `relic save` warns with the file name and count (never the value). Review that file and add it to `redact` or `secrets` in the tool profile.

## 4. First backup

```bash
relic scan -v                 # installed tools, paths and sizes
relic ui                      # choose tools and destinations, then save settings
touch /mnt/nas-backup/.relic-target   # marker for each local destination
relic init                    # create repositories on all enabled destinations
relic save --dry-run          # list what would be saved
relic save                    # back up
relic snapshots               # see the snapshots
relic check                   # make sure the restore test passes
```

- Try one destination with `--dest <name>` (`relic init --dest r2`, `relic save --dest r2`).
- Save only some tools with `--tool <name>` (`relic save --tool claude-code`).
- To leave out skills, add your own scripts and so on, see [section 9](#9-choosing-content-and-extra-paths).
- Results are in the Web UI's log tab and in `~/.local/state/relic/relic.log`.

## 5. Scheduling and retention

### Scheduling

Turn on "run daily" in the Web UI / TUI and save, or:

```bash
relic schedule install    # register (time from [schedule] time, default 03:45)
relic schedule status
relic schedule uninstall
```

| OS | Mechanism | Notes |
|---|---|---|
| Linux | systemd user timer (`relic-save.timer`) | Missed runs start at next boot; start is randomized by up to 15 min. Run `sudo loginctl enable-linger $USER` to run while logged out |
| macOS | launchd (`com.relic-backup.save`) | Runs after wake if the Mac was asleep. Log: `~/.local/state/relic/launchd.log` |

The schedule runs `relic save` only. Run `relic check` about once a week by hand, or register it separately.

### Retention

After each save, old snapshots are removed, keeping (per machine, per destination):

```toml
[retention]
daily = 14     # one per day for the last 14 days
weekly = 8     # one per week for the 8 weeks before that
monthly = 12   # one per month for the 12 months before that
```

History grows a little each day and restic deduplicates, so many snapshots cost little space. There is no per-destination retention yet; lower the global numbers if a destination is tight.

## 6. Verifying (check)

```bash
relic check               # all enabled destinations
relic check --dest nas    # one destination
```

1. `restic check --read-data-subset=5%` verifies the repository structure and reads part of the data (5% by default).
2. Ten random files (by default) from the latest snapshot are restored and compared byte for byte.

```toml
[check]
read_subset = "5%"        # share of data read each time; "100%" reads everything (slow)
restore_test_files = 10   # number of files in the restore test
```

A backup only counts once you have restored from it. Run `relic check` at least monthly, and do a full restore ([section 7](#7-restoring)) about once a year.

## 7. Restoring

### One tool, same machine

```bash
relic snapshots                                    # snapshots with host names
relic restore codex --target ~/restore-codex       # from the latest snapshot
relic restore codex --target ~/restore-codex --dest nas --snapshot 1a2b3c4d
```

- The target must be an **empty folder**. Originals are never overwritten.
- Files keep their absolute paths, e.g. `~/restore-codex/home/<user>/.codex/config.toml`.
- Redacted copies are under `~/restore-codex/home/<user>/.local/state/relic/staging/redacted/...`. Put the keys back before using them.
- Check the contents, then copy what you need back:

```bash
rsync -av ~/restore-codex/home/$USER/.codex/ ~/.codex/
```

> [!WARNING]
> Without `--snapshot`, `latest` (the newest snapshot in the repository) is used. If several machines share a repository, that may be another machine's. Check host names with `relic snapshots` and pass `--snapshot`. One repository per machine avoids this.

### New or reinstalled machine

1. Install the OS, restic and relic ([README](../../README.md#install)).
2. Export the password and cloud keys from 1Password into `~/.config/relic/` ([section 3](#use-file-for-scheduled-runs)).
3. The old `config.toml` is gone, so set the destinations again in `relic ui` pointing at the **same locations** (do not initialize; reuse the existing repositories).
4. Check that `relic snapshots` shows the old machine's snapshots.
5. For each tool, `relic restore <tool> --target ~/restore-<tool>`, then copy back.
6. Log in again in each tool and put back the redacted API keys.

If the home path changed (different user name, Mac → Linux, …), `relic restore` looks for the current machine's paths and finds nothing. Use restic directly:

```bash
export RESTIC_REPOSITORY="/mnt/nas-backup/relic/evox2"
export RESTIC_PASSWORD_FILE=~/.config/relic/password
restic snapshots --tag relic
restic ls <snapshot-id> | grep '/.claude/' | head            # find the original paths
restic restore <snapshot-id> --target ~/restore-all --include '/home/olduser/.claude'
```

For cloud destinations, also `export` the variables from `env` (`AWS_ACCESS_KEY_ID`, …).

## 8. Troubleshooting

| Message / symptom | Cause | Fix |
|---|---|---|
| `目印ファイルが見えない: …（未マウント？）` (marker not found, not mounted?) | USB HDD unplugged or NAS unmounted | Plug in / mount and retry. Expected on days the disk is unplugged |
| `保存先のフォルダがない: …` (destination folder missing) | Parent of `repository` does not exist | Check the path and mount point |
| `リポジトリが初期化されていない（relic init で作る）` (not initialized) | New destination | `relic init --dest <name>` |
| `1Password から読めなかった: …` (could not read from 1Password) | Not signed in to `op`, or `op://` used in a scheduled run | `op signin` for manual runs; switch to `file:` for the schedule |
| `パスワードファイルを読めない: …` (cannot read password file) | Missing file or permissions | Check the path and `chmod 600` |
| `restic が見つからない` (restic not found) | restic not installed or not on the timer's PATH | Install with `apt` / `brew`; check `which restic` |
| Backup runs but fails at the end | No delete permission for `forget --prune` (cloud key, append-only rest-server) | Grant delete permission. If you keep append-only, prune old snapshots on the NAS side separately |
| `注意: 秘密らしい値が N 件ある` (N possible secrets) | A file to be saved still contains something like an API key | Review the file; add it to `redact` or `secrets` in the profile |
| `別の relic が実行中` (another relic is running) | A scheduled and a manual run overlapped | Wait; only one runs at a time |
| `取り出し先が空ではない` (target not empty) | `--target` already has files | Use a new empty folder |
| Web UI does not open (on a server) | It listens on 127.0.0.1 only | `ssh -L 8765:127.0.0.1:8765 <server>`, or use `relic tui` |

Logs: `~/.local/state/relic/relic.log` (plus `launchd.log` for scheduled runs on macOS). Last result: `last-run.json`.

## 9. Choosing content and extra paths

### Kinds of content

Each tool's content is split into kinds that you can switch off per tool.

| Kind (name used in `skip`) | Examples |
|---|---|
| Instructions (`instructions`) | CLAUDE.md, AGENTS.md, GEMINI.md, Cline / Cursor rules |
| Skills (`skills`) | `~/.claude/skills`, `~/.codex/skills`, `~/.grok/skills` |
| Agents & commands (`agents`) | `~/.claude/agents` and `commands`, Codex prompts, Cline workflows |
| Hooks & scripts (`hooks`) | `~/.claude/hooks`, Codex hooks.json |
| Plugins & extensions (`plugins`) | Claude Code plugin lists, Gemini CLI extensions |
| Other settings (`settings`) | settings.json, config.toml, … |
| Settings with keys (`redact`) | `~/.claude.json`, MCP configs, … saved as redacted copies |
| History (`history`) | Sessions and conversation history |

- Web UI: open "中身を選ぶ" (choose content) on a tool's row and untick the kinds to leave out.
- TUI: select the tool, move to the lower table with Tab, and toggle with space or Enter.
- Config file: list them in `skip`.

```toml
[tools.claude-code]
enabled = true
config = true      # switches everything except history
history = true
skip = ["plugins", "agents"]
```

`relic scan -v` shows sizes and paths per kind, and marks left-out kinds with "（外す）".

### Extra paths

Add files or folders that no tool profile covers: your own scripts, tools without a profile (`~/.kiro`, `~/.codeium/windsurf`, …), MCP server configs, and so on.

```toml
[[extra]]
name = "scripts"                    # must differ from tool names
path = "~/scripts"                  # file, folder or wildcard
exclude = ["node_modules", ".venv", "*.log"]
enabled = true

[[extra]]
name = "kiro"
path = "~/.kiro"
exclude = ["extensions"]
enabled = true

[[extra]]
name = "windsurf-mcp"
path = "~/.codeium/windsurf/mcp_config.json"
redact = true                       # save a redacted copy (files only)
enabled = true
```

- `exclude` entries that do not start with `/` or `~` apply only under that path; they do not affect other tools.
- Credential files (`.credentials.json`, `auth.json`, `*.pem`, …) are never saved, even inside extra paths, and the secret scan still runs.
- `/` and your whole home folder are not allowed; narrow the path.
- `redact = true` works for files only. For configs inside a folder, use a wildcard such as `~/.coderouter/*.yaml`.
- Restore by name: `relic restore scripts --target ~/restore-scripts`

## 10. Project AI files, referenced scripts and inventory

### Project AI files

Repositories also hold AI files that never reach GitHub: `CLAUDE.local.md`, `.claude/settings.local.json`, a gitignored `.mcp.json`, … When a disk dies the code comes back but these do not. Tell relic where to look and it collects them from the Git repositories below.

```toml
[projects]
roots = ["~/works", "~/workspace"]   # where to look; "/" is not allowed
max_depth = 4                         # how deep to look for repositories (1–8)
```

- Only files Git does **not** track (untracked or gitignored) are saved. Tracked files are on GitHub already.
- Files looked for: `CLAUDE.local.md`, `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `.cursorrules`, `.clinerules`, `.claude/` (skills, agents, commands, hooks, settings), `.mcp.json`, `.cursor/` (rules, mcp.json), `.gemini/`, `.codex/`, `.kiro/` (steering, specs, hooks), `.serena/`, `opencode.json`, Aider config and history, …
- Files that often contain keys (`.mcp.json`, `.claude/settings*.json`, …) are saved as redacted copies.
- Folders such as `node_modules` and `.venv`, and repositories nested inside repositories, are skipped.
- In the UIs this appears as the tool "プロジェクトの AI ファイル" (project AI files); kinds can be switched off as usual.
- Restore: `relic restore projects --target ~/restore-projects`. On a new machine, set `[projects] roots` first (the roots are restored as a whole).

### Scripts referenced from settings

Scripts called by Claude Code's statusLine / hooks (`settings.json`) and Codex's notify (`config.toml`) are included automatically even outside `~/.claude` (kind: hooks & scripts). Only your own scripts are included (text starting with `#!`, or extensions such as `.sh`, `.py`, `.js`); symlinks are followed to the real file. App bundles (`.app`), system or package-manager paths (`/usr/`, `/opt/`, `/Applications/`, …), binaries, files over 1 MB and data such as JSON are left out. Check the `hooks` lines in `relic scan -v`.

### Installed tools inventory

Each save writes `inventory.txt` with the lists from brew, npm, pnpm, bun, uv, pipx, cargo, apt, snap, VS Code / Cursor extensions and Ollama models — names and versions only — as a guide for reinstalling.

```bash
relic restore inventory --target ~/restore-inventory
```

Turn it off with `[inventory] enabled = false` (or the checkbox in the Web UI).
