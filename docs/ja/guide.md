# バックアップガイド

relic-backup で、AI コーディングツールの設定と履歴を「なくならない形」で残すための手順。保存先の書き方、パスワードと鍵の扱い、毎日の運用、取り出し方までをまとめる。

- 対象バージョン: v0.1.7
- コマンドの一覧は [README](../../README.ja.md#使い方)

## 目次

1. [組み方の例（3-2-1）](#1-組み方の例3-2-1)
2. [保存先の設定](#2-保存先の設定)
3. [パスワードと鍵の管理](#3-パスワードと鍵の管理)
4. [最初のバックアップ](#4-最初のバックアップ)
5. [定期実行と世代管理](#5-定期実行と世代管理)
6. [確認（check）](#6-確認check)
7. [取り出し（restore）](#7-取り出しrestore)
8. [困ったとき](#8-困ったとき)
9. [保存する中身の選び方と追加のパス](#9-保存する中身の選び方と追加のパス)
10. [プロジェクトの AI ファイル・参照スクリプト・ツール一覧](#10-プロジェクトの-ai-ファイル参照スクリプトツール一覧)

---

## 1. 組み方の例（3-2-1）

バックアップは「3つのコピー、2種類の媒体、1つは別の場所」が基本。relic は同じ内容を有効な保存先すべてに送るので、保存先を並べるだけでこの形になる。

```mermaid
flowchart LR
    A["開発機<br/>~/.claude, ~/.codex …"] -->|"relic save"| B["NAS<br/>（毎日）"]
    A -->|"relic save"| C["USB HDD<br/>（つないだ日）"]
    A -->|"relic save"| D["Cloudflare R2<br/>（毎日・別の場所）"]
```

| 構成 | 向いている人 | 保存先 |
|---|---|---|
| 最小 | まず1つ | USB HDD か NAS |
| 標準 | 家に NAS がある | NAS + R2（または S3） |
| 3-2-1 | 失うと困る | NAS + USB HDD + R2 |

決めておくこと:

- **マシンごとにリポジトリを分ける。** Mac と EVO-X2 のように複数台で使うときは、`.../relic/mac`、`.../relic/evox2` のように場所を分ける。同じリポジトリに入れても動くが、`relic restore` の既定値 `latest` が「別のマシンの最新」を指すことがある（[7章](#7-取り出しrestore)）。
- **USB HDD は常時つながない。** つないだ日にだけ保存し、普段は外しておく。つないでいない日は目印ファイルが見えないので、その保存先だけ止まり、他は続く。
- **クラウドを1つは入れる。** 家の NAS と USB HDD は、火事・盗難・落雷では一緒に失われる。

## 2. 保存先の設定

保存先は `relic ui`（Web）の「保存先」タブか、`relic tui`、または `~/.config/relic/config.toml` の `[[destinations]]` で設定する。

### 共通の項目

| 項目 | 必須 | 意味 |
|---|---|---|
| `name` | ○ | 保存先の名前。`--dest` で指定するときに使う |
| `type` | ○ | `local` / `sftp` / `s3` / `b2` / `rest` |
| `repository` | ○ | restic のリポジトリの場所。ローカルの保存先は `~` も使える（v0.1.7 以降。v0.1.6 以前は絶対パスで書く） |
| `password` | ○ | リポジトリのパスワードの参照。`op://` / `file:` / `env:`（[3章](#3-パスワードと鍵の管理)） |
| `env` | | restic に渡す環境変数（クラウドのキーなど）。値は参照でも、そのままの文字列でもよい |
| `marker` | | 目印ファイル。これが見えないとその保存先だけ止める |
| `enabled` | | `false` にすると `relic save` の対象から外す（`--dest` で名前を指定すれば使える） |

### どの種類を使うか

| 保存先 | `type` | 目印ファイル | 備考 |
|---|---|---|---|
| USB HDD | `local` | 必須 | マウント先のパスを書く |
| NAS（NFS / SMB でマウント） | `local` | 必須 | 一番簡単。マウントは OS 側で |
| NAS（SSH で入れる） | `sftp` | 不要 | マウント不要。鍵認証が必要 |
| NAS（rest-server を立てる） | `rest` | 不要 | append-only にもできる |
| AWS S3 | `s3` | 不要 | |
| S3 互換（MinIO・Wasabi など） | `s3` | 不要 | URL にエンドポイントを書く |
| Cloudflare R2 | `s3` | 不要 | S3 互換として使う |
| Backblaze B2 | `s3` を推奨 | 不要 | restic は B2 の S3 互換 API を推奨している |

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

- **目印ファイルは必ず置く。** HDD を外しているとき、`/Volumes/BackupHDD` や `/mnt/usb-backup` は「ただの空フォルダ」として残ることがある。目印が無いと relic はそこへ書き込み、内蔵ディスクを埋めてしまう。目印があれば「目印ファイルが見えない（未マウント？）」と出して、その保存先だけ止まる。
- 目印はリポジトリの中ではなく、**ディスクの一番上**に置く。
- Linux のサーバーでは自動マウントされないので、fstab に UUID で書き、`nofail` を付けて、つないでいない日に起動が止まらないようにする。

```text
UUID=xxxx-xxxx  /mnt/usb-backup  ext4  defaults,nofail,x-systemd.device-timeout=10s  0  2
```

### NAS（NFS / SMB でマウント）

```toml
[[destinations]]
name = "nas"
type = "local"
repository = "/mnt/nas-backup/relic/evox2"
password = "file:~/.config/relic/password"
marker = "/mnt/nas-backup/.relic-target"
enabled = true
```

Linux（NFS）の fstab の例。`nofail` と `_netdev` で、NAS が落ちていても起動が止まらないようにする:

```text
nas.lan:/mnt/pool/backup  /mnt/nas-backup  nfs  defaults,_netdev,nofail,x-systemd.device-timeout=10s  0  0
```

macOS で NFS をマウントする例（Mac の UID と NAS 側の持ち主が違うときは、下の Mapall を使う）:

```bash
mkdir -p ~/nas
sudo mount -t nfs -o resvport,rw,nolocks,locallocks nas.lan:/mnt/pool/backup/relic ~/nas
```

macOS は Finder の「サーバへ接続」で SMB をマウントすると `/Volumes/<共有名>` になる。ログインし直すと外れていることがあるので、目印ファイルは必ず置く。

NAS 側でできること:

- **NAS のスナップショットを有効にする**（TrueNAS なら ZFS の定期スナップショット）。開発機が乗っ取られてリポジトリを消されても、NAS の側から戻せる。
- relic 用のデータセット（共有フォルダ）を分け、開発機以外から書けないようにする。
- **TrueNAS の NFS で Permission denied になるとき**：NFS は持ち主を UID で比べるので、Mac（UID 501）と Linux（UID 1000）が混ざると書けない。relic 用のデータセットを持ち主のユーザーとグループで 770 にし、NFS 共有の「マップオールユーザー／グループ」にそのユーザーを指定する。共有を許可するホストは、使うマシンの IP だけに絞る。

筆者の環境（TrueNAS の NFS、2026-12-08〜09）での結果：

| マシン | 1 回目の保存 | 2 回目の保存 | check・取り出し | 目印ファイル |
|---|---|---|---|---|
| Mac（14 ツール） | 約 28 秒、新規 25,390 ファイル | 約 22 秒、新規 0・変更 16 | 一致 | 外すと止まった |
| Ubuntu Server 26.04（Claude Code のみ） | NAS と R2 の両方で約 16 秒 | 約 12 秒 | 一致 | ― |

### NAS（SFTP）

マウントせずに SSH で書く。鍵認証でパスワードなしにログインできる必要がある。

```toml
[[destinations]]
name = "nas-sftp"
type = "sftp"
repository = "sftp:backup@nas.lan:/mnt/pool/backup/relic/evox2"
password = "file:~/.config/relic/password"
enabled = true
```

`~/.ssh/config` に `Host nas` を書いてあれば `sftp:nas:/mnt/pool/backup/relic/evox2` とも書ける。ポートを変えている場合は `sftp://backup@nas.lan:2222//mnt/pool/backup/relic/evox2`（`//` で絶対パス）。

### NAS（rest-server）

NAS で [rest-server](https://github.com/restic/rest-server) を動かす方法。`--append-only` で起動すると、開発機からは追記しかできなくなる。ただし relic は保存のたびに古い世代を消す（[5章](#5-定期実行と世代管理)）ので、append-only にすると保存の後半が失敗する。append-only にする場合の扱いは [8章](#8-困ったとき) を参照。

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

- エンドポイントはバケットのリージョンのものを書く。バケット名をホスト名に入れる書き方（`<bucket>.s3.amazonaws.com`）は使えない。
- IAM ユーザーはこのバケット専用にする（[3章](#クラウドのキーの権限)）。

### S3 互換（MinIO・Wasabi など）

```toml
[[destinations]]
name = "minio"
type = "s3"
repository = "s3:https://minio.lan:9000/<bucket>/relic/evox2"
password = "file:~/.config/relic/password"
env = { AWS_ACCESS_KEY_ID = "file:~/.config/relic/minio-id", AWS_SECRET_ACCESS_KEY = "file:~/.config/relic/minio-secret" }
enabled = true
```

- `s3:https://<エンドポイント>/<バケット>/<パス>` の形。
- リージョンを要求するサービスでは `AWS_DEFAULT_REGION` を `env` に足す（restic の既定は `us-east-1`）。
- Backblaze B2 もこの形で使う: `s3:https://s3.<リージョン>.backblazeb2.com/<bucket>/relic/evox2`。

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

1. Cloudflare のダッシュボードで R2 のバケットを作る。
2. 「R2 API トークン」を作る。権限は「オブジェクトの読み取りと書き込み」、対象はそのバケットだけにする。
3. 表示されたアクセスキー ID とシークレットを、それぞれ `r2-id` / `r2-secret` に保存する（[3章](#3-パスワードと鍵の管理)）。
4. `<account_id>` はダッシュボードの R2 の画面に出ている。

> [!NOTE]
> R2 での保存・`relic check`・取り出しは、2026-12-08 に macOS で確認済み。画面ごとの手順と結果は [Cloudflare R2 を保存先にする](cloudflare-r2.md) にまとめた。

## 3. パスワードと鍵の管理

### 参照の書き方

設定ファイルにはパスワードや鍵の値を書かず、どこから読むかだけを書く。

| 書き方 | 読む場所 | 向いている使い方 |
|---|---|---|
| `op://Vault/Item/field` | 1Password CLI（`op read`） | 手で実行するとき |
| `file:~/.config/relic/password` | ファイル（前後の空白は除く） | 定期実行 |
| `env:RELIC_PASSWORD` | 環境変数 | CI や、別のツールから渡すとき |

`password` はこの3つのどれかでないとエラーになる。`env` の値は参照でも、`auto` のような文字列そのままでもよい。

### 定期実行では `file:` を使う

`op://` は 1Password にサインインしている必要があるため、夜中のタイマーからは読めない。定期実行で使う保存先は `file:` にする。

```bash
mkdir -p ~/.config/relic && chmod 700 ~/.config/relic
op read "op://Private/relic-backup/password" > ~/.config/relic/password   # 1Password から書き出す例
chmod 600 ~/.config/relic/password
```

1Password のサービスアカウント（`OP_SERVICE_ACCOUNT_TOKEN`）を使えば `op://` のまま定期実行もできるが、そのトークン自体をどこかに置く必要がある点は `file:` と変わらない。

### パスワードを失くすと戻せない

restic のリポジトリは暗号化されている。**パスワードを失くすと、バックアップがあっても中身を取り出せない。**

- パスワードは 1Password などに保存し、緊急用キット（1Password の Emergency Kit）を紙で持っておく。
- 開発機のディスクが壊れたとき、`~/.config/relic/password` も一緒に消える。パスワードの正本は必ず開発機の外に置く。
- 保存先ごとにパスワードを変えてもよいが、控えるものが増える。全部同じでも、リポジトリの場所が違えば問題ない。

### クラウドのキーの権限

- **バケット専用にする。** 他のバケットや管理権限は付けない。
- **削除の権限は必要。** relic は保存のたびに `restic forget --prune` で古い世代を消すので、キーに削除の権限が無いと保存の後半が失敗する。
- 乗っ取り対策として「消せないバックアップ」が欲しい場合は、キーの権限を絞るのではなく、保存先の側で守る: NAS なら ZFS スナップショット、S3 ならバージョニングとライフサイクルルール、R2 ならバケットのロック。

### 保存されないもの

relic は次を選択に関係なく保存しない。復元したあとは入れ直す必要がある。

- 認証情報のファイル（`~/.claude/.credentials.json`、`~/.codex/auth.json` など）→ 復元後に各ツールでログインし直す
- 設定ファイルの中の API キー → `***REDACTED-BY-RELIC***` に置き換えて保存している。取り出したあと、キーだけ入れ直す

保存するファイルの中に API キーらしい値が残っていると、`relic save` が「注意: 秘密らしい値が N 件ある: <ファイル名>」と知らせる（値は表示しない）。出たら、そのファイルの扱いを見直す（ツールの定義で `redact` か `secrets` に足す）。

## 4. 最初のバックアップ

```bash
relic scan -v                 # 入っているツールと、対象のパス・サイズ
relic ui                      # 対象のツールと保存先を設定して「設定を保存」
touch /mnt/nas-backup/.relic-target   # 目印ファイル（local の保存先ごとに）
relic init                    # 有効な保存先すべてにリポジトリを作る
relic save --dry-run          # 何が入るかだけ確認
relic save                    # バックアップ
relic snapshots               # できたスナップショットを確認
relic check                   # 取り出しテストまで通ることを確認
```

- 保存先を1つだけ試すときは `--dest <name>` を付ける（`relic init --dest r2`、`relic save --dest r2`）。
- 特定のツールだけ保存するときは `--tool <name>`（`relic save --tool claude-code`）。
- スキルだけ外す、自作のスクリプトを足す、といった調整は [9章](#9-保存する中身の選び方と追加のパス)。
- 結果は Web の「ログ」タブ、または `~/.local/state/relic/relic.log` に残る。

## 5. 定期実行と世代管理

### 定期実行

Web / TUI で「毎日実行する」をオンにして保存するか、次のコマンドで登録する。

```bash
relic schedule install    # 登録（時刻は [schedule] time、既定 03:45）
relic schedule status     # 登録済みか
relic schedule uninstall  # 解除
```

| OS | しくみ | 補足 |
|---|---|---|
| Linux | systemd のユーザータイマー（`relic-save.timer`） | 電源が落ちていた日は次の起動時に実行。開始は最大15分ずらす。ログアウト中も動かすには `sudo loginctl enable-linger $USER` |
| macOS | launchd（`com.relic-backup.save`） | スリープ中だった場合は復帰後に実行。ログは `~/.local/state/relic/launchd.log` |

定期実行は `relic save` だけを行う。`relic check` は週に1回くらい手で実行するか、別に登録する。

### 世代管理

保存のたびに、古いスナップショットを次の数だけ残して消す（マシンごと、保存先ごと）。

```toml
[retention]
daily = 14     # 直近14日は1日1つ
weekly = 8     # その前の8週は週に1つ
monthly = 12   # その前の12か月は月に1つ
```

履歴は毎日少しずつ増えるだけなので、restic の重複排除が効いて、世代を多く残しても容量はそれほど増えない。容量が厳しい保存先だけ減らしたい場合は、今のところ保存先ごとの設定はないので、全体の数を減らす。

## 6. 確認（check）

```bash
relic check               # 有効な保存先すべて
relic check --dest nas    # 1つだけ
```

1. `restic check --read-data-subset=5%` でリポジトリの整合性と、データの一部（既定 5%）を読んで確かめる。
2. 最新のスナップショットからファイルを10個（既定）ランダムに選んで実際に取り出し、中身が一致するかを比べる。

```toml
[check]
read_subset = "5%"        # 毎回読む割合。"100%" で全部（時間がかかる）
restore_test_files = 10   # 取り出しテストのファイル数
```

バックアップは「取り出せて初めて意味がある」。少なくとも月に1回は `relic check` を通し、年に1回くらいは [7章](#7-取り出しrestore) の手順で丸ごと取り出してみる。

## 7. 取り出し（restore）

### 同じマシンで、ツール1つ分を戻す

```bash
relic snapshots                                    # スナップショットとマシン名の一覧
relic restore codex --target ~/restore-codex       # 最新から取り出す
relic restore codex --target ~/restore-codex --dest nas --snapshot 1a2b3c4d
```

- 取り出し先は**空のフォルダ**でなければならない。元の場所は上書きしない。
- ファイルは元の絶対パスの形で入る。例: `~/restore-codex/home/<user>/.codex/config.toml`
- キーを伏せたコピーは `~/restore-codex/home/<user>/.local/state/relic/staging/redacted/...` の下に入る（元のパスの形）。キーを入れ直してから使う。
- 中身を確かめてから、必要なものだけ元の場所にコピーする:

```bash
rsync -av ~/restore-codex/home/$USER/.codex/ ~/.codex/
```

> [!WARNING]
> `--snapshot` を省略すると `latest`（そのリポジトリで一番新しいもの）を使う。複数のマシンで同じリポジトリを使っている場合は別のマシンのものになることがあるので、`relic snapshots` でマシン名を見て `--snapshot` で指定する。マシンごとにリポジトリを分けておけばこの問題は起きない。

### 新しいマシン・入れ直したマシンに戻す

ディスクが壊れて入れ直した場合の順番:

1. OS を入れ、restic と relic を入れる（[README の入れ方](../../README.ja.md#入れ方)）。
2. 1Password からパスワードとクラウドのキーを `~/.config/relic/` に書き出す（[3章](#定期実行では-file-を使う)）。
3. 壊れる前の `config.toml` は手元に無いので、`relic ui` で保存先を**同じ場所**に設定し直す（初期化はしない。既にあるリポジトリを使う）。
4. `relic snapshots` で、壊れたマシンのスナップショットが見えることを確かめる。
5. ツールごとに `relic restore <tool> --target ~/restore-<tool>` で取り出し、元の場所へコピーする。
6. 各ツールでログインし直し、伏せてあった API キーを入れ直す。

ホームのパスが変わった場合（ユーザー名を変えた、Mac → Linux など）は、`relic restore` は今のマシンのパスで探すため見つからない。そのときは restic を直接使う:

```bash
export RESTIC_REPOSITORY="/mnt/nas-backup/relic/evox2"
export RESTIC_PASSWORD_FILE=~/.config/relic/password
restic snapshots --tag relic
restic ls <snapshot-id> | grep '/.claude/' | head            # 元のパスを確かめる
restic restore <snapshot-id> --target ~/restore-all --include '/home/olduser/.claude'
```

クラウドの場合は、`env` に書いていた変数（`AWS_ACCESS_KEY_ID` など）も `export` する。

## 8. 困ったとき

| 表示・症状 | 原因 | 対処 |
|---|---|---|
| `目印ファイルが見えない: …（未マウント？）` | USB HDD を外している、NAS のマウントが外れている | つないで（マウントして）からもう一度。外している日はこれで正常 |
| `保存先のフォルダがない: …` | `repository` の親フォルダが無い | パスを確かめる。マウント先が正しいか |
| `リポジトリが初期化されていない（relic init で作る）` | 新しい保存先 | `relic init --dest <name>` |
| `1Password から読めなかった: …` | `op` にサインインしていない、定期実行で `op://` を使っている | 手で実行するなら `op signin`。定期実行なら `file:` に変える |
| `パスワードファイルを読めない: …` | ファイルが無い、権限 | パスと `chmod 600` を確かめる |
| `restic が見つからない` | restic が入っていない、タイマーから PATH が通っていない | `apt` / `brew` で入れる。`which restic` を確かめる |
| 保存は進んだが最後に失敗する | `forget --prune` に削除の権限が無い（クラウドのキー、rest-server の append-only） | キーに削除の権限を足す。append-only を続けるなら、古い世代の削除は NAS 側で別に行う |
| `注意: 秘密らしい値が N 件ある` | 保存するファイルに API キーらしい値が残っている | ファイルを確かめ、ツールの定義で `redact` か `secrets` に足す |
| `別の relic が実行中` | 定期実行と手の実行が重なった | 終わるのを待つ（同時に1つしか動かない） |
| `取り出し先が空ではない` | `--target` に既にファイルがある | 新しい空のフォルダを指定する |
| Web 画面が開かない（サーバー上） | 127.0.0.1 だけで待ち受けている | `ssh -L 8765:127.0.0.1:8765 <server>` でトンネルするか、`relic tui` |

ログ: `~/.local/state/relic/relic.log`（macOS の定期実行は `launchd.log` も）。最後の実行結果は `last-run.json`。

## 9. 保存する中身の選び方と追加のパス

### 中身の種類

ツールの中身は次の種類に分かれていて、ツールごとに外せる。

| 種類（`skip` に書く名前） | 中身の例 |
|---|---|
| 指示ファイル（`instructions`） | CLAUDE.md・AGENTS.md・GEMINI.md、Cline / Cursor のルール |
| スキル（`skills`） | `~/.claude/skills`、`~/.codex/skills`、`~/.grok/skills` |
| エージェント・コマンド（`agents`） | `~/.claude/agents`・`commands`、Codex の prompts、Cline の Workflows |
| フック・スクリプト（`hooks`） | `~/.claude/hooks`、Codex の hooks.json |
| プラグイン・拡張（`plugins`） | Claude Code のプラグイン一覧、Gemini CLI の extensions |
| その他の設定（`settings`） | settings.json、config.toml など |
| キーを含む設定（`redact`） | `~/.claude.json`、MCP の設定など。キーを伏せたコピーを保存する |
| 履歴（`history`） | セッション・会話の履歴 |

- Web 画面：ツールの行の「中身を選ぶ」を開き、外したい種類のチェックを外す。
- TUI：ツールの表で行を選び、下の表に Tab で移って space か Enter で切り替える。
- 設定ファイル：`skip` に書く。

```toml
[tools.claude-code]
enabled = true
config = true      # 履歴以外をまとめて切り替える
history = true
skip = ["plugins", "agents"]
```

`relic scan -v` で、種類ごとのサイズとパス、外している種類（「（外す）」）が見える。

### 追加のパス

ツールの定義にないファイルやフォルダを足す。自作のスクリプト、定義のない AI ツールの設定（`~/.kiro`、`~/.codeium/windsurf` など）、MCP サーバーの設定などに使う。

```toml
[[extra]]
name = "scripts"                    # ツールの名前とは別にする
path = "~/scripts"                  # ファイル・フォルダ・ワイルドカード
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
redact = true                       # キーを伏せたコピーを保存する（ファイルだけ）
enabled = true
```

- `exclude` のうち `/` や `~` で始まらないものは、そのパスの下だけに効く。他のツールの保存対象には影響しない。
- 認証情報のファイル（`.credentials.json`・`auth.json`・`*.pem` など）は、追加のパスの中でも保存しない。秘密らしい値の検査もかかる。
- `/` とホームフォルダ全体は指定できない。範囲を絞る。
- `redact = true` はファイルだけ。フォルダの中の設定を伏せたいときは `~/.coderouter/*.yaml` のようにワイルドカードで書く。
- 取り出しは名前で行う：`relic restore scripts --target ~/restore-scripts`

## 10. プロジェクトの AI ファイル・参照スクリプト・ツール一覧

### プロジェクトの AI ファイル

リポジトリの中にも、GitHub に残らない AI 用ファイルがある。`CLAUDE.local.md`、`.claude/settings.local.json`、gitignore した `.mcp.json` などで、ディスクが壊れるとコードは戻っても、これらは消える。探す場所を指定すると、その下の Git リポジトリからこれらを集める。

```toml
[projects]
roots = ["~/works", "~/workspace"]   # 探す場所。/ は不可
max_depth = 4                         # 何階層下までリポジトリを探すか（1〜8）
```

- Git に**入っていない**もの（未追跡・gitignore されたもの）だけを保存する。Git に入っているものは GitHub にあるので対象外。
- 探すファイル：`CLAUDE.local.md`・`CLAUDE.md`・`AGENTS.md`・`GEMINI.md`、`.cursorrules`・`.clinerules`、`.claude/`（skills・agents・commands・hooks・settings）、`.mcp.json`、`.cursor/`（rules・mcp.json）、`.gemini/`、`.codex/`、`.kiro/`（steering・specs・hooks）、`.serena/`、`opencode.json`、Aider の設定と履歴など。
- `.mcp.json`・`.claude/settings*.json` などキーが入りやすいものは、キーを伏せたコピーを保存する。
- `node_modules`・`.venv` などの中や、リポジトリの中のリポジトリは探さない。
- 画面ではツールの一覧に「プロジェクトの AI ファイル」として出る。中身の種類ごとに外せる。
- 取り出し：`relic restore projects --target ~/restore-projects`。新しいマシンでは、先に `[projects] roots` を同じように書いておく（探す場所ごと取り出す）。

### 設定から参照されているスクリプト

Claude Code の `settings.json` の statusLine・hooks、Codex の `config.toml` の notify が呼んでいるスクリプトは、`~/.claude` の外にあっても自動で対象にする（中身の種類は「フック・スクリプト」）。入れるのは自作のスクリプト（`#!` で始まるテキスト、または `.sh`・`.py`・`.js` などの拡張子）だけ。リンクは実体をたどる。アプリの中（`.app`）・`/usr/`・`/opt/`・`/Applications/` などシステムやパッケージ管理の下・バイナリ・1 MB を超えるもの・JSON などのデータは入れない（入れ直せば戻るもの、または設定ではないもの）。`relic scan -v` の `hooks` の行で確かめられる。

### 入れているツールの一覧

保存のたびに、brew・npm・pnpm・bun・uv・pipx・cargo・apt・snap、VS Code / Cursor の拡張、Ollama のモデルの一覧を `inventory.txt` にして一緒に保存する。中身は入れず、名前とバージョンだけ。新しいマシンで入れ直すときの手がかりにする。

```bash
relic restore inventory --target ~/restore-inventory
```

いらなければ `[inventory] enabled = false`（Web 画面の「入れているツールの一覧も保存する」）。
