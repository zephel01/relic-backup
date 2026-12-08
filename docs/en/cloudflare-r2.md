# Using Cloudflare R2 as a destination

How to use Cloudflare R2 with relic-backup: create a bucket and a token in the Cloudflare dashboard, configure relic, and test saving and restoring.

- Tested with relic-backup v0.1.4+, macOS, 2026-12-08 (save, `relic check` and restore all succeeded)
- All destination types: [Backup guide](guide.md#cloudflare-r2)

> [!NOTE]
> The Cloudflare dashboard labels below are given in English; the Japanese UI shows them translated.

## 1. Cost

R2 has a monthly free tier (10 GB storage, 1 million Class A and 10 million Class B operations, no egress fees). The free tier applies to the **Standard** storage class only. AI tool settings and history are usually under 1 GB (about 0.5 GB on the author's Mac including history), and daily saves only send changes. Check the current terms on the [R2 pricing page](https://developers.cloudflare.com/r2/pricing/).

## 2. Create a bucket

**R2 Object Storage** → **Create bucket**.

| Item | Setting |
|---|---|
| Bucket name | e.g. `relic-backup` (lowercase letters, digits, hyphens, 3–63 chars; cannot be changed later) |
| Location | **Automatic**. Do not specify a jurisdiction (it changes the endpoint) |
| Default storage class | **Standard** (Infrequent Access is outside the free tier and charges for retrieval; restic reads data when checking) |

Leave public access **disabled**.

## 3. Create a token

R2 Object Storage overview → **Account Details** → **Manage API Tokens** → **Create Account API token**.

> Create it from the R2 page, not from the general "Account API Tokens" page with templates such as Edit zone DNS. Tokens created on the R2 page show the S3-compatible Access Key ID and Secret Access Key directly.

| Item | Setting |
|---|---|
| Token name | One per machine (`relic-mac`, `relic-evox2`, …) so you can revoke just one |
| Permissions | **Object Read & Write** (not Admin Read & Write, which can create and delete buckets) |
| Specify bucket(s) | **Apply to specific buckets only** → `relic-backup` |
| TTL | e.g. 1 year. An expired token makes nightly saves fail quietly; put the renewal date in a reminder |
| Client IP address filtering | Empty (saves fail if your home IP changes) |

The result page shows the **Access Key ID**, **Secret Access Key** and **endpoint** (`https://<ACCOUNT_ID>.r2.cloudflarestorage.com`). The secret is shown only once: store it in your password manager right away. Never paste it into chats or issues.

## 4. Store the keys and password

```bash
mkdir -p ~/.config/relic && chmod 700 ~/.config/relic
# Input is not echoed and not saved in shell history (zsh syntax; in bash: read -rsp "Access Key ID: " v)
read -rs "?Access Key ID: " v && print -r -- "$v" > ~/.config/relic/r2-id; echo
read -rs "?Secret Access Key: " v && print -r -- "$v" > ~/.config/relic/r2-secret; echo
unset v
openssl rand -base64 32 > ~/.config/relic/password     # new restic password
chmod 600 ~/.config/relic/{r2-id,r2-secret,password}
cat ~/.config/relic/password    # store it in your password manager; without it the backup cannot be restored
```

Use `file:` so scheduled runs can read them (`op://` needs a signed-in 1Password session).

## 5. Add the destination to relic

```toml
[[destinations]]
name = "r2"
type = "s3"
repository = "s3:https://<ACCOUNT_ID>.r2.cloudflarestorage.com/relic-backup/<machine>"
password = "file:~/.config/relic/password"
env = { AWS_ACCESS_KEY_ID = "file:~/.config/relic/r2-id", AWS_SECRET_ACCESS_KEY = "file:~/.config/relic/r2-secret", AWS_DEFAULT_REGION = "auto" }
enabled = true
```

Use a different `<machine>` per machine (`mac`, `evox2`, …). R2's region is `auto`. The Web UI (`relic ui` → destinations → "＋ S3 互換（R2 など）") writes the same thing.

## 6. Test

```bash
relic init --dest r2
time relic save --dest r2               # first run sends everything
time relic save --dest r2               # second run sends only changes
relic snapshots --dest r2
relic check --dest r2
relic restore codex --target ~/restore-test --dest r2
diff -r ~/restore-test$HOME/.codex/skills ~/.codex/skills && echo "identical"
rm -rf ~/restore-test
```

Result on the author's Mac (2026-12-08, 14 tools): init OK; first save about 33 s (25,392 new files); second save about 26 s (0 new, 16 changed — most of the time is the tool inventory and the file scan); `relic check` OK (10 files restored and compared); restored files identical. On Ubuntu Server 26.04 (2026-12-09, Claude Code only, saved together with a NAS): first save about 16 s, second about 12 s, `relic check` and restore OK, and a run from the systemd timer succeeded.

**Delete permission (optional):** relic prunes old snapshots after each save (`restic forget --prune`). The token is described as "read, write and list", so check once that deletion works:

```bash
export RESTIC_REPOSITORY="s3:https://<ACCOUNT_ID>.r2.cloudflarestorage.com/relic-backup/<machine>"
export RESTIC_PASSWORD_FILE=~/.config/relic/password AWS_DEFAULT_REGION=auto
export AWS_ACCESS_KEY_ID=$(cat ~/.config/relic/r2-id) AWS_SECRET_ACCESS_KEY=$(cat ~/.config/relic/r2-secret)
restic forget <second snapshot ID> --prune     # 403 means no delete permission
unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY RESTIC_REPOSITORY RESTIC_PASSWORD_FILE
```

Then schedule it: `relic schedule install`

## 7. Operating notes

- **Token expiry**: nightly saves just fail. Keep a renewal reminder and look at the Web UI log now and then.
- **Usage**: the R2 overview shows storage and operations; add a budget alert if you like.
- **Undeletable backups**: removing delete permission breaks relic's pruning. Protect on the storage side instead (e.g. R2 bucket locks).
- **Password**: without the restic password the backup cannot be restored. Keep it in a password manager and on paper.
- **Old tokens**: remove unused "all buckets / Admin Read & Write" tokens on the same page.

## 8. Troubleshooting

| Message | Cause | Fix |
|---|---|---|
| `403`, `SignatureDoesNotMatch`, `InvalidAccessKeyId` | Mistyped keys (including spaces), token scoped to another bucket | Recreate `r2-id` / `r2-secret`; check the token's bucket |
| `no such host` | Wrong account ID, or a bucket with a jurisdiction | Copy the endpoint again from the R2 page |
| `NoSuchBucket` | Wrong bucket name | Check `repository` |
| Save runs but fails at the end | No delete permission (`forget --prune`) | Run the delete check in section 6; recreate the token |
| `リポジトリが初期化されていない` (not initialized) | New destination | `relic init --dest r2` |
